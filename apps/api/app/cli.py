"""Operator commands. Run from apps/api, for example::

    uv run --env-file ../../.env python -m app.cli setup
    uv run --env-file ../../.env python -m app.cli search "electronics return" --date 2026-12-05

Every command that writes runs in one transaction: it either completes or changes nothing.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.session import make_engine, make_session_factory, session_scope
from app.policy.corpus import DEFAULT_POLICY_DIR, CorpusError, load_corpus
from app.policy.indexing import index_policies
from app.policy.ingest import ingest_corpus
from app.policy.retrieval.embeddings import Embedder, EmbeddingUnavailable, FastEmbedEmbedder
from app.policy.retrieval.service import PolicyRetriever
from app.policy.retrieval.types import RetrievalMethod
from app.policy.temporal import CaseScope
from app.seed.runner import seed_template

ALEMBIC_INI = DEFAULT_POLICY_DIR.parent / "alembic.ini"


def _factory(*, owner: bool = False) -> sessionmaker[Session]:
    """Sessions as the runtime role, or as the schema owner for work the runtime role may
    not do (purging a workspace)."""
    settings = Settings()  # type: ignore[call-arg]
    url = settings.migration_database_url if owner else settings.database_url
    if url is None:
        raise SystemExit("error: MIGRATION_DATABASE_URL must be set to reset a workspace")
    return make_session_factory(make_engine(url.get_secret_value()))


def _embedder(name: str) -> Embedder | None:
    if name == "none":
        return None
    try:
        return FastEmbedEmbedder()
    except EmbeddingUnavailable as exc:
        print(f"warning: {exc}; continuing with keyword index only", file=sys.stderr)
        return None


def cmd_migrate(_: argparse.Namespace) -> None:
    cfg = Config(str(ALEMBIC_INI))
    command.upgrade(cfg, "head")
    print("database migrated to head")


def cmd_lint(_: argparse.Namespace) -> None:
    docs = load_corpus()
    clauses = sum(len(d.clauses) for d in docs)
    print(f"policy corpus OK: {len(docs)} documents, {clauses} clauses")


def cmd_ingest(_: argparse.Namespace) -> None:
    docs = load_corpus()
    with session_scope(_factory()) as session:
        report = ingest_corpus(session, docs)
    print(
        f"policies: {report.documents_created} documents, {report.versions_created} versions, "
        f"{report.clauses_created} clauses, {report.relationships_created} relationships "
        f"created; {report.unchanged_clauses} clauses unchanged"
    )


def cmd_seed(args: argparse.Namespace) -> None:
    with session_scope(_factory(owner=args.reset)) as session:
        result = seed_template(session, reset=args.reset)
    state = "created" if result.created else "already present (no changes)"
    print(f"workspace {result.workspace_slug}: {state}; checksum {result.checksum[:12]}")


def cmd_index(args: argparse.Namespace) -> None:
    embedder = _embedder(args.embedder)
    with session_scope(_factory()) as session:
        report = index_policies(session, embedder, rebuild_vectors=args.rebuild_vectors)
    model = f"{report.embedding_model} ({report.embedding_model_version})"
    print(
        f"index: {report.keyword_rows_created} keyword rows, {report.vector_rows_created} vector "
        f"rows created, {report.rows_unchanged} unchanged; embeddings: "
        f"{model if report.embedding_model else 'none'}"
    )


def cmd_setup(args: argparse.Namespace) -> None:
    cmd_migrate(args)
    cmd_ingest(args)
    cmd_seed(args)
    cmd_index(args)


def cmd_search(args: argparse.Namespace) -> None:
    embedder = _embedder(args.embedder)
    scope_values = (args.region, args.tier, args.category, args.reason)
    scope = (
        CaseScope(
            region=args.region,
            tier=args.tier,
            category=args.category,
            reason=args.reason,
        )
        if any(value is not None for value in scope_values)
        else None
    )
    with _factory()() as session:
        retriever = PolicyRetriever(session, embedder=embedder)
        result = retriever.search(
            args.query,
            limit=args.limit,
            in_force_on=date.fromisoformat(args.date) if args.date else None,
            scope=scope,
            methods=(RetrievalMethod.BM25, RetrievalMethod.VECTOR),
        )
    print(f"query: {result.query!r}  methods: {[m.value for m in result.methods_used]}  "
          f"fusion: {result.fusion}")  # fmt: skip
    if result.degraded:
        print(f"degraded: {result.degradation_reason}")
    print("Scores order results; they are not confidence or proof of support.")
    for e in result.evidence:
        ranks = ", ".join(f"{r.method.value}#{r.rank} ({r.raw_score:.3f})" for r in e.method_ranks)
        valid = f"{e.effective_from}..{e.effective_to or 'open'}"
        print(f"{e.fused_rank}. {e.clause_id} {e.citation} [{valid}] rrf={e.rrf_score:.4f} "
              f"{ranks}\n   {e.heading}")  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply Alembic migrations").set_defaults(func=cmd_migrate)
    sub.add_parser("lint-policies", help="parse and lint the corpus").set_defaults(func=cmd_lint)
    sub.add_parser("ingest-policies", help="record new policy clauses").set_defaults(
        func=cmd_ingest
    )
    seed = sub.add_parser("seed", help="create the template workspace (idempotent)")
    seed.add_argument("--reset", action="store_true", help="delete and rebuild the workspace")
    seed.set_defaults(func=cmd_seed)
    for name, func, text in (
        ("index-policies", cmd_index, "build the retrieval index"),
        ("setup", cmd_setup, "migrate, ingest, seed and index in order"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("--embedder", choices=("none", "fastembed"), default="none")
        p.add_argument("--rebuild-vectors", action="store_true")
        if name == "setup":
            p.add_argument("--reset", action="store_true")
        p.set_defaults(func=func)
    search = sub.add_parser("search", help="hybrid search over the policy corpus")
    search.add_argument("query")
    search.add_argument("--date", help="only clauses in force on this ISO date")
    search.add_argument("--limit", type=int, default=5)
    search.add_argument("--embedder", choices=("none", "fastembed"), default="none")
    search.add_argument("--region")
    search.add_argument("--tier")
    search.add_argument("--category")
    search.add_argument("--reason")
    search.set_defaults(func=cmd_search)

    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        args.func(args)
    except CorpusError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
