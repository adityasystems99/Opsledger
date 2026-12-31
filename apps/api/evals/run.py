"""One command: build a throwaway seeded database, run both suites, write the report.

From apps/api::

    uv run --env-file ../../.env python -m evals.run

Needs runtime, migration-owner and database-admin URLs for PostgreSQL with pgvector. Your
data is not touched: everything runs in a uniquely named database that is dropped afterwards.
``--record`` additionally stores the results in DATABASE_URL.

Exit status is 1 if any check failed or errored. Pending cases do not fail the run.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url

from app.agent.groq import GroqBrain
from app.agent.offline import OfflineBrain
from app.config import Settings
from app.db.base import utcnow
from app.db.scratch import scratch_database
from app.db.session import make_engine, make_session_factory, session_scope
from app.domain.enums import EvalMode
from app.policy.corpus import load_corpus
from app.policy.indexing import index_policies
from app.policy.ingest import ingest_corpus
from app.seed.runner import seed_template
from app.seed.scenarios import SEED_VERSION
from evals.harness import (
    END_TO_END,
    build_report,
    record_run,
    run_case,
    summarise,
    write_report,
)
from evals.model import CASES_DIR, load_cases, validate_mandatory
from evals.scenarios import build_runners

API_DIR = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__)
    parser.add_argument("--report-dir", type=Path, default=API_DIR / "evals" / "reports")
    parser.add_argument("--record", action="store_true", help="also store results in the database")
    parser.add_argument(
        "--live",
        action="store_true",
        help="use the Groq model named by GROQ_MODEL instead of the offline interpreter",
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    config = Settings()  # type: ignore[call-arg]
    database_url = config.database_url.get_secret_value()
    if config.test_database_admin_url is None:
        raise RuntimeError("TEST_DATABASE_ADMIN_URL must be set to run evaluations")
    if config.migration_database_url is None:
        raise RuntimeError("MIGRATION_DATABASE_URL must be set to run evaluations")
    runners, mode, brain = END_TO_END, EvalMode.DETERMINISTIC, OfflineBrain.name
    if args.live:
        key = config.groq_api_key.get_secret_value().strip() if config.groq_api_key else ""
        if not key:
            raise RuntimeError("--live needs GROQ_API_KEY")
        runners = build_runners(lambda: GroqBrain(key, config.groq_model))
        mode, brain = EvalMode.LIVE, config.groq_model
    mandatory = load_cases(CASES_DIR / "mandatory.yaml")
    validate_mandatory(mandatory)
    foundation = load_cases(CASES_DIR / "foundation.yaml")

    started = utcnow()
    with scratch_database(
        database_url,
        "eval",
        admin_database_url=config.test_database_admin_url.get_secret_value(),
        owner_database_url=config.migration_database_url.get_secret_value(),
    ) as eval_url:
        database_name = make_url(eval_url).database
        if database_name is None:
            raise RuntimeError("evaluation database URL must name a database")
        migration_url = make_url(config.migration_database_url.get_secret_value()).set(
            database=database_name
        )
        cfg = Config(str(API_DIR / "alembic.ini"))
        cfg.attributes.update(
            database_url=migration_url.render_as_string(hide_password=False),
            configure_logger=False,
        )
        command.upgrade(cfg, "head")
        engine = make_engine(eval_url)
        try:
            factory = make_session_factory(engine)
            with session_scope(factory) as session:
                ingest_corpus(session, load_corpus())
                seeded = seed_template(session)
                index_policies(session)
            suites = {
                "mandatory": [run_case(c, factory, runners=runners) for c in mandatory],
                "foundation": [run_case(c, factory) for c in foundation],
            }
        finally:
            engine.dispose()

    settings = {
        "seed_version": SEED_VERSION,
        "seed_checksum": seeded.checksum,
        "retrieval": "bm25",
        "brain": brain,
    }
    report = build_report(suites, started=started, finished=utcnow(), settings=settings, mode=mode)
    json_path, md_path = write_report(report, args.report_dir)

    for name, results in suites.items():
        s = summarise(results)
        print(f"\n{name} suite: {s.passed} passed, {s.failed} failed, {s.errored} errored, "
              f"{s.pending} pending (of {s.total})")  # fmt: skip
        for r in results:
            note = r.error or r.pending_reason or ""
            print(
                f"  {r.status.value:23} {r.case_id:5} {r.title}" + (f"  [{note}]" if note else "")
            )
            for a in r.assertions:
                if not a.passed:
                    print(f"      failed {a.check}: {a.detail}")

    if args.record:
        target = make_engine(database_url)
        try:
            with session_scope(make_session_factory(target)) as session:
                for name, results in suites.items():
                    record_run(session, name, results, started=started, settings=settings,
                               report_path=str(json_path), mode=mode)  # fmt: skip
        finally:
            target.dispose()

    print(f"\nreport: {md_path}")
    bad = sum(summarise(r).failed + summarise(r).errored for r in suites.values())
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
