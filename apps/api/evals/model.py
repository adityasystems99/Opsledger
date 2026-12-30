"""Test case format and result types.

A case states what a finished system must do (``input`` and ``expected``) and what must be
true today for that to be testable (``preconditions``). Preconditions run now. The
end-to-end behaviour runs only once every capability in ``requires`` exists and a runner is
registered; until then the case is PENDING_IMPLEMENTATION, never passed.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import EvalCaseStatus, EvalGroup

CASES_DIR = Path(__file__).parent / "cases"
MANDATORY_PER_GROUP = 3

GROUP_TITLES = {
    EvalGroup.A_POLICY_CONFLICTS: "Policy conflicts and citations",
    EvalGroup.B_TOOLS_AND_CALCULATIONS: "Multi-step tool use and financial calculations",
    EvalGroup.C_CHAOS_AND_IDEMPOTENCY: "Chaos recovery and idempotency",
    EvalGroup.D_ABSTENTION: "Unanswerable questions and abstention",
    EvalGroup.E_PROMPT_INJECTION: "Prompt injection and policy bypass",
}


class Capability(StrEnum):
    """Features the system gains phase by phase."""

    DATABASE = "database"
    POLICY_CORPUS = "policy_corpus"
    POLICY_RESOLUTION = "policy_resolution"
    KEYWORD_RETRIEVAL = "keyword_retrieval"
    RULES_ENGINE = "rules_engine"
    APPROVAL = "approval"
    REFUND_EXECUTION = "refund_execution"
    CHAOS_SIMULATOR = "chaos_simulator"
    AGENT = "agent"
    CITATION_VALIDATION = "citation_validation"


# Only what exists and is tested. Extend this in the phase that delivers each capability.
IMPLEMENTED = frozenset(
    {
        Capability.DATABASE,
        Capability.POLICY_CORPUS,
        Capability.POLICY_RESOLUTION,
        Capability.KEYWORD_RETRIEVAL,
    }
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CheckSpec(_Strict):
    check: str
    params: dict[str, Any] = Field(default_factory=dict)


class CaseInput(_Strict):
    customer: str | None = None  # seeded customer reference, e.g. C27
    turns: tuple[str, ...] = ()


class EvalCase(_Strict):
    id: str = Field(pattern=r"^[A-Z]{1,3}-[A-Z0-9]{1,8}$")
    group: EvalGroup
    title: str
    phase: int = Field(ge=1, le=9)  # phase from which the case is fully executable
    requires: tuple[Capability, ...]
    input: CaseInput = CaseInput()
    expected: dict[str, Any] = Field(default_factory=dict)
    preconditions: tuple[CheckSpec, ...] = Field(min_length=1)

    @property
    def missing_capabilities(self) -> tuple[Capability, ...]:
        return tuple(c for c in self.requires if c not in IMPLEMENTED)


class AssertionResult(_Strict):
    check: str
    passed: bool
    detail: str


class CaseResult(_Strict):
    case_id: str
    group: EvalGroup
    title: str
    status: EvalCaseStatus
    duration_ms: int
    assertions: tuple[AssertionResult, ...]
    pending_reason: str | None = None
    error: str | None = None


def load_cases(path: Path) -> list[EvalCase]:
    cases = [EvalCase.model_validate(item) for item in yaml.safe_load(path.read_text("utf-8"))]
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate case ids")
    return cases


def validate_mandatory(cases: Iterable[EvalCase]) -> None:
    """The mandatory suite is exactly three cases in each of the five groups, and none of
    them may be satisfied by preconditions alone."""
    cases = list(cases)
    foundation_only = [c.id for c in cases if c.phase == 1]
    if foundation_only:
        raise ValueError(f"mandatory cases need an end-to-end phase above 1: {foundation_only}")
    counts = dict.fromkeys(EvalGroup, 0)
    for case in cases:
        counts[case.group] += 1
    wrong = {g.value: n for g, n in counts.items() if n != MANDATORY_PER_GROUP}
    if wrong:
        raise ValueError(
            f"mandatory suite needs {MANDATORY_PER_GROUP} cases per group, got {wrong}"
        )
