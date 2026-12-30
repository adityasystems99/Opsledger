"""The evaluation harness must never report success for behaviour that does not exist."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import utcnow
from app.db.models import EvaluationResult
from app.db.session import make_session_factory
from app.domain.enums import EvalCaseStatus, EvalGroup
from evals.checks import CHECKS, Context
from evals.harness import (
    END_TO_END,
    build_report,
    record_run,
    render_markdown,
    run_case,
    summarise,
    write_report,
)
from evals.model import (
    CASES_DIR,
    IMPLEMENTED,
    AssertionResult,
    Capability,
    CheckSpec,
    EvalCase,
    load_cases,
    validate_mandatory,
)

MANDATORY = load_cases(CASES_DIR / "mandatory.yaml")
FOUNDATION = load_cases(CASES_DIR / "foundation.yaml")


@pytest.fixture
def factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


def test_mandatory_suite_is_fifteen_cases_three_per_group() -> None:
    validate_mandatory(MANDATORY)
    assert len(MANDATORY) == 15
    assert [sum(c.group == g for c in MANDATORY) for g in EvalGroup] == [3, 3, 3, 3, 3]


def test_suite_validation_rejects_wrong_shapes() -> None:
    with pytest.raises(ValueError, match="per group"):
        validate_mandatory(MANDATORY[:-1])
    with pytest.raises(ValueError, match="above 1"):
        validate_mandatory([*MANDATORY[:-1], MANDATORY[-1].model_copy(update={"phase": 1})])


def test_every_referenced_check_exists() -> None:
    for case in [*MANDATORY, *FOUNDATION]:
        for spec in case.preconditions:
            assert spec.check in CHECKS, f"{case.id}: {spec.check}"


def test_unbuilt_features_are_not_claimed_as_implemented() -> None:
    for capability in (
        Capability.RULES_ENGINE,
        Capability.APPROVAL,
        Capability.REFUND_EXECUTION,
        Capability.CHAOS_SIMULATOR,
        Capability.AGENT,
        Capability.CITATION_VALIDATION,
    ):
        assert capability not in IMPLEMENTED
    assert dict(END_TO_END) == {}


@pytest.mark.integration
@pytest.mark.parametrize("case", MANDATORY, ids=lambda c: c.id)
def test_mandatory_preconditions_hold_and_case_stays_pending(
    case: EvalCase, factory: sessionmaker[Session]
) -> None:
    result = run_case(case, factory)
    assert result.error is None
    assert [a.detail for a in result.assertions if not a.passed] == []
    assert result.status == EvalCaseStatus.PENDING_IMPLEMENTATION
    assert result.pending_reason


@pytest.mark.integration
@pytest.mark.parametrize("case", FOUNDATION, ids=lambda c: c.id)
def test_foundation_checks_pass(case: EvalCase, factory: sessionmaker[Session]) -> None:
    result = run_case(case, factory)
    assert result.status == EvalCaseStatus.PASSED, result


@pytest.mark.integration
def test_a_failing_precondition_fails_the_case(factory: sessionmaker[Session]) -> None:
    broken = MANDATORY[0].model_copy(
        update={
            "preconditions": (
                CheckSpec(check="days_since_delivery", params={"order": "ORD-1030", "days": 3}),
            )
        }
    )
    result = run_case(broken, factory)
    assert result.status == EvalCaseStatus.FAILED
    assert "expected 3, got 10" in result.assertions[0].detail


@pytest.mark.integration
def test_a_crashing_check_is_an_error_not_a_pass(factory: sessionmaker[Session]) -> None:
    broken = FOUNDATION[0].model_copy(update={"preconditions": (CheckSpec(check="nope"),)})
    result = run_case(broken, factory)
    assert result.status == EvalCaseStatus.ERROR
    assert "unknown check" in (result.error or "")


@pytest.mark.integration
def test_a_runner_cannot_run_while_capabilities_are_missing(
    factory: sessionmaker[Session],
) -> None:
    def optimistic(_: Context, __: EvalCase) -> Sequence[AssertionResult]:
        return [AssertionResult(check="fake", passed=True, detail="claims success")]

    result = run_case(MANDATORY[0], factory, runners={MANDATORY[0].id: optimistic})
    assert result.status == EvalCaseStatus.PENDING_IMPLEMENTATION
    assert all(a.check != "fake" for a in result.assertions)


@pytest.mark.integration
def test_report_states_that_nothing_was_measured(
    factory: sessionmaker[Session], tmp_path: Path
) -> None:
    results = [run_case(c, factory) for c in MANDATORY]
    summary = summarise(results)
    assert (summary.passed, summary.pending, summary.pass_rate) == (0, 15, None)
    report = build_report({"mandatory": results}, started=utcnow(), finished=utcnow(), settings={})
    json_path, md_path = write_report(report, tmp_path)
    assert json_path.exists()
    text = md_path.read_text(encoding="utf-8")
    assert "not measured" in text
    assert "0 passed" in text and "15 pending implementation" in text
    assert render_markdown(report) == text


@pytest.mark.integration
def test_results_can_be_recorded_in_the_database(db: Session) -> None:
    factory = sessionmaker(bind=db.connection(), join_transaction_mode="create_savepoint")
    results = [run_case(c, factory) for c in FOUNDATION]
    run = record_run(
        db, "foundation", results, started=utcnow(), settings={"k": 1}, report_path="x"
    )
    assert (run.total_cases, run.passed, run.pending) == (5, 5, 0)
    stored = db.scalar(
        select(func.count())
        .select_from(EvaluationResult)
        .where(EvaluationResult.evaluation_run_id == run.id)
    )
    assert stored == 5
