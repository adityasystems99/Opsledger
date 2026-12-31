"""Run cases, summarise results, write reports and optionally record them in the database."""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.agent.offline import OfflineBrain
from app.db.base import utcnow
from app.db.models import EvaluationResult, EvaluationRun
from app.domain.enums import EvalCaseStatus, EvalGroup, EvalMode, EvalRunStatus
from evals.checks import CHECKS, CheckFailed, Context
from evals.model import GROUP_TITLES, AssertionResult, CaseResult, EvalCase
from evals.scenarios import EndToEnd, build_runners

# A mandatory case can only be PASSED by a runner registered here.
END_TO_END: Mapping[str, EndToEnd] = build_runners(OfflineBrain)


def run_case(
    case: EvalCase,
    factory: sessionmaker[Session],
    *,
    runners: Mapping[str, EndToEnd] | None = None,
) -> CaseResult:
    """Run preconditions and, if possible, the end-to-end behaviour.

    Preconditions are rolled back. A runner commits, in a workspace of its own, so
    ``factory`` must point at a throwaway database.
    """
    runners = END_TO_END if runners is None else runners
    started = time.perf_counter()
    assertions: list[AssertionResult] = []
    error: str | None = None
    pending: str | None = None
    with factory() as session:
        context = Context(session)
        try:
            for spec in case.preconditions:
                check = CHECKS.get(spec.check)
                if check is None:
                    raise ValueError(f"unknown check {spec.check!r}")
                try:
                    detail = check(context, **spec.params)
                    assertions.append(AssertionResult(check=spec.check, passed=True, detail=detail))
                except CheckFailed as exc:
                    assertions.append(
                        AssertionResult(check=spec.check, passed=False, detail=str(exc))
                    )
            if case.phase > 1 and all(a.passed for a in assertions):
                missing = case.missing_capabilities
                runner = runners.get(case.id)
                if missing:
                    pending = "needs " + ", ".join(c.value for c in missing)
                elif runner is None:
                    pending = "no end-to-end runner registered"
                else:
                    session.rollback()
                    assertions.extend(runner(factory, case))
        except Exception as exc:  # a broken case must be reported, not stop the run
            error = f"{type(exc).__name__}: {next(iter(str(exc).splitlines()), '')}"
            assertions.extend(getattr(exc, "checks", ()))  # what was observed before it
        finally:
            session.rollback()

    if error is not None:
        status = EvalCaseStatus.ERROR
    elif not all(a.passed for a in assertions):
        status = EvalCaseStatus.FAILED
    elif pending is not None:
        status = EvalCaseStatus.PENDING_IMPLEMENTATION
    else:
        status = EvalCaseStatus.PASSED
    return CaseResult(
        case_id=case.id,
        group=case.group,
        title=case.title,
        status=status,
        duration_ms=int((time.perf_counter() - started) * 1000),
        assertions=tuple(assertions),
        pending_reason=pending,
        error=error,
    )


@dataclass(frozen=True)
class Summary:
    total: int
    passed: int
    failed: int
    pending: int
    errored: int

    @property
    def pass_rate(self) -> float | None:
        """Share of executed cases that passed. None when nothing could be executed."""
        executed = self.passed + self.failed + self.errored
        return self.passed / executed if executed else None


def summarise(results: Sequence[CaseResult]) -> Summary:
    def count(status: EvalCaseStatus) -> int:
        return sum(r.status == status for r in results)

    return Summary(
        total=len(results),
        passed=count(EvalCaseStatus.PASSED),
        failed=count(EvalCaseStatus.FAILED),
        pending=count(EvalCaseStatus.PENDING_IMPLEMENTATION),
        errored=count(EvalCaseStatus.ERROR),
    )


def git_state(directory: Path) -> tuple[str | None, bool]:
    """(commit, has uncommitted changes); (None, False) outside a git checkout."""

    def git(*args: str) -> str:
        return subprocess.run(  # noqa: S603 (fixed arguments)
            ["git", "-C", str(directory), *args],  # noqa: S607 (git from PATH)
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    try:
        return git("rev-parse", "HEAD"), bool(git("status", "--porcelain"))
    except (OSError, subprocess.CalledProcessError):
        return None, False


def build_report(
    suites: Mapping[str, Sequence[CaseResult]],
    *,
    started: datetime,
    finished: datetime,
    settings: dict[str, Any],
    mode: EvalMode = EvalMode.DETERMINISTIC,
) -> dict[str, Any]:
    commit, dirty = git_state(Path(__file__).parent)
    return {
        "generated_by": "python -m evals.run",
        "mode": mode.value,
        "git_commit": commit,
        "uncommitted_changes": dirty,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "settings": settings,
        "suites": {
            name: {
                "summary": {
                    **asdict(summarise(results)),
                    "pass_rate_of_executed": summarise(results).pass_rate,
                },
                "cases": [r.model_dump(mode="json") for r in results],
            }
            for name, results in suites.items()
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# OpsLedger evaluation report",
        "",
        "Generated by `python -m evals.run`. Do not edit by hand.",
        "",
        f"- Commit: `{report['git_commit']}`"
        + (" (with uncommitted changes)" if report["uncommitted_changes"] else ""),
        f"- Mode: {report['mode']}"
        + (
            " (no language model is called: the offline rule-based interpreter)"
            if report["mode"] == EvalMode.DETERMINISTIC.value
            else f" (model {report['settings'].get('brain')})"
        ),
        f"- Started: {report['started_at']}",
        f"- Seed: {report['settings'].get('seed_version')} "
        f"(`{str(report['settings'].get('seed_checksum'))[:12]}`)",
        "",
    ]
    for name, suite in report["suites"].items():
        s = suite["summary"]
        rate = s["pass_rate_of_executed"]
        lines += [
            f"## {name.capitalize()} suite",
            "",
            f"{s['total']} cases: {s['passed']} passed, {s['failed']} failed, "
            f"{s['errored']} errored, {s['pending']} pending implementation.",
            "Pass rate: "
            + (
                f"{rate:.0%} of executed cases."
                if rate is not None
                else "not measured; no case could be executed end to end."
            ),
            "",
            "| Case | Group | Status | Checks | Note |",
            "|---|---|---|---|---|",
        ]
        for case in suite["cases"]:
            ok = sum(a["passed"] for a in case["assertions"])
            note = case["error"] or case["pending_reason"] or ""
            failures = [a["detail"] for a in case["assertions"] if not a["passed"]]
            if failures:
                note = "; ".join(failures)
            group = f"{case['group']}. {GROUP_TITLES[EvalGroup(case['group'])]}"
            lines.append(
                f"| {case['case_id']}: {case['title']} | {group} | {case['status']} "
                f"| {ok}/{len(case['assertions'])} | {note.replace('|', '/')} |"
            )
        lines.append("")
    lines += [
        "For pending cases, the checks column counts preconditions only (fixtures and policy",
        "resolution). They say the case can be tested later, not that the behaviour works.",
        "",
    ]
    return "\n".join(lines)


def write_report(report: dict[str, Any], directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path, md_path = directory / "latest.json", directory / "latest.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    md_path.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    return json_path, md_path


def record_run(
    session: Session,
    suite: str,
    results: Sequence[CaseResult],
    *,
    started: datetime,
    settings: dict[str, Any],
    report_path: str,
    mode: EvalMode = EvalMode.DETERMINISTIC,
) -> EvaluationRun:
    """Store one suite run in ``evaluation_runs`` / ``evaluation_results``."""
    s = summarise(results)
    commit, _ = git_state(Path(__file__).parent)
    run = EvaluationRun(
        suite=suite,
        mode=mode.value,
        status=EvalRunStatus.COMPLETED.value,
        git_commit=commit,
        started_at=started,
        finished_at=utcnow(),
        total_cases=s.total,
        passed=s.passed,
        failed=s.failed,
        pending=s.pending,
        errored=s.errored,
        settings=settings,
        report_path=report_path,
    )
    session.add(run)
    session.flush()
    for r in results:
        session.add(
            EvaluationResult(
                evaluation_run_id=run.id,
                case_id=r.case_id,
                group_code=r.group.value,
                status=r.status.value,
                duration_ms=r.duration_ms,
                assertions=[a.model_dump() for a in r.assertions],
                error=r.error,
            )
        )
    session.flush()
    return run
