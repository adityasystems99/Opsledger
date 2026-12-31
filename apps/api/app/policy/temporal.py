"""Temporal policy resolution and conflict detection (foundation).

Given a governing date and the facts that scope a case, decide which clauses apply, which are
superseded, and where applicable clauses conflict, following POL-10 section 2:

1. supersession (POL-10-2.1): a clause in force on the governing date replaces the clauses it
   supersedes, from its effective date and only while it is in force;
2. priority (POL-10-2.3): higher wins;
3. specificity (POL-10-2.4): more restricted scope dimensions wins;
4. otherwise unresolved (POL-10-2.5): no automated decision, escalate.

Conflicts are found two ways: declared CONFLICTS_WITH relationships, and parameter clashes
(two applicable clauses giving the same parameter different values).

This module is pure: no database, no model, no clock. The rules engine (Phase 3) reads
parameters through ``ResolvedPolicy.parameter`` and must refuse to decide when the result is
UNRESOLVED.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from itertools import combinations
from zoneinfo import ZoneInfo

from app.domain.enums import (
    ALL,
    AccountTierCode,
    ConflictResolution,
    ProductCategory,
    RefundReason,
    RegionCode,
)
from app.policy.corpus import ClauseSource, ParamValue

INDIA = ZoneInfo("Asia/Kolkata")


def governing_date_for(order_placed_at: datetime) -> date:
    """POL-10-2.2: the order's placement date in India Standard Time."""
    if order_placed_at.tzinfo is None:
        raise ValueError("order_placed_at must be timezone-aware")
    return order_placed_at.astimezone(INDIA).date()


def in_force(clause: ClauseSource, on: date) -> bool:
    return clause.effective_from <= on and (clause.effective_to is None or on < clause.effective_to)


SCOPE_VALUES: dict[str, tuple[str, ...]] = {
    "region": tuple(RegionCode),
    "tier": tuple(AccountTierCode),
    "category": tuple(ProductCategory),
    "reason": tuple(RefundReason),
}


@dataclass(frozen=True)
class CaseScope:
    """Facts that select clauses. ``None`` means unknown: only ALL-scoped clauses match it."""

    region: str | None = None
    tier: str | None = None
    category: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        # A typo would silently drop the specific rules and leave the general ones.
        for name, allowed in SCOPE_VALUES.items():
            value = getattr(self, name)
            if value is not None and value not in allowed:
                raise ValueError(f"unknown {name} {value!r}: expected one of {', '.join(allowed)}")

    def admits(self, clause: ClauseSource) -> bool:
        pairs = (
            (clause.region, self.region),
            (clause.tier, self.tier),
            (clause.category, self.category),
            (clause.reason, self.reason),
        )
        return all(scope in (ALL, fact) for scope, fact in pairs)


class ConflictKind(StrEnum):
    DECLARED = "DECLARED"
    PARAMETER_CLASH = "PARAMETER_CLASH"


@dataclass(frozen=True)
class Supersession:
    clause_id: str
    superseded_by: str
    effective_from: date


@dataclass(frozen=True)
class Conflict:
    clause_a: str
    clause_b: str
    kind: ConflictKind
    parameter: str | None
    resolution: ConflictResolution
    winner: str | None
    declared_resolution: ConflictResolution | None = None

    @property
    def declared_mismatch(self) -> bool:
        return self.declared_resolution is not None and self.declared_resolution != self.resolution


class ParameterStatus(StrEnum):
    RESOLVED = "RESOLVED"
    UNRESOLVED = "UNRESOLVED"
    ABSENT = "ABSENT"


@dataclass(frozen=True)
class ParameterResolution:
    key: str
    status: ParameterStatus
    value: ParamValue | None
    clause_id: str | None
    contenders: tuple[str, ...]


@dataclass(frozen=True)
class ResolvedPolicy:
    governing_date: date
    scope: CaseScope
    recorded_as_of: datetime | None
    applicable: tuple[ClauseSource, ...]
    superseded: tuple[Supersession, ...]
    conflicts: tuple[Conflict, ...]
    _by_id: dict[str, ClauseSource] = field(repr=False, compare=False, default_factory=dict)

    @property
    def applicable_ids(self) -> tuple[str, ...]:
        return tuple(c.clause_id for c in self.applicable)

    @property
    def has_unresolved_conflict(self) -> bool:
        return any(c.resolution == ConflictResolution.UNRESOLVED for c in self.conflicts)

    def parameter(self, key: str) -> ParameterResolution:
        """The governing value, or UNRESOLVED for every key while any conflict is unresolved:
        the whole case is escalated (POL-10-2.5), so no part of it may look decided."""
        holders = [c for c in self.applicable if key in c.parameters]
        contenders = tuple(c.clause_id for c in holders)
        if not holders:
            return ParameterResolution(key, ParameterStatus.ABSENT, None, None, ())
        winner = next(
            (
                c
                for c in holders
                if all(
                    _beats(c, other) or other.parameters[key] == c.parameters[key]
                    for other in holders
                    if other is not c
                )
            ),
            None,
        )
        if winner is None or self.has_unresolved_conflict:
            return ParameterResolution(key, ParameterStatus.UNRESOLVED, None, None, contenders)
        return ParameterResolution(
            key, ParameterStatus.RESOLVED, winner.parameters[key], winner.clause_id, contenders
        )


def _precedence(a: ClauseSource, b: ClauseSource) -> tuple[ConflictResolution, str | None]:
    if a.priority != b.priority:
        return ConflictResolution.PRIORITY, (a if a.priority > b.priority else b).clause_id
    if a.specificity != b.specificity:
        return ConflictResolution.SPECIFICITY, (a if a.specificity > b.specificity else b).clause_id
    return ConflictResolution.UNRESOLVED, None


def _beats(a: ClauseSource, b: ClauseSource) -> bool:
    return _precedence(a, b)[1] == a.clause_id


class PolicyResolver:
    """Resolves clauses for a case. Build once per corpus snapshot; ``resolve`` is pure."""

    def __init__(self, clauses: Iterable[ClauseSource]) -> None:
        self._clauses = tuple(sorted(clauses, key=lambda c: c.clause_id))
        self._by_id = {c.clause_id: c for c in self._clauses}
        self._declared: dict[frozenset[str], ConflictResolution] = {}
        for c in self._clauses:
            for decl in c.conflicts_with:
                self._declared[frozenset((c.clause_id, decl.clause))] = decl.resolution

    @property
    def clauses(self) -> tuple[ClauseSource, ...]:
        return self._clauses

    def declared_conflicts(self) -> dict[frozenset[str], ConflictResolution]:
        return dict(self._declared)

    def resolve(
        self, governing_date: date, scope: CaseScope, *, recorded_as_of: datetime | None = None
    ) -> ResolvedPolicy:
        known = [
            c for c in self._clauses if recorded_as_of is None or c.recorded_at <= recorded_as_of
        ]
        live = [c for c in known if in_force(c, governing_date)]

        superseded: list[Supersession] = []
        applicable: list[ClauseSource] = []
        for clause in live:
            if not scope.admits(clause):
                continue
            # A regional or tier-specific addendum replaces the rule only where it applies.
            by = [s for s in live if clause.clause_id in s.supersedes and scope.admits(s)]
            if by:
                superseded.extend(
                    Supersession(clause.clause_id, s.clause_id, s.effective_from) for s in by
                )
            else:
                applicable.append(clause)

        conflicts: list[Conflict] = []
        for a, b in combinations(applicable, 2):
            declared = self._declared.get(frozenset((a.clause_id, b.clause_id)))
            clashes = sorted(
                key
                for key in a.parameters.keys() & b.parameters.keys()
                if a.parameters[key] != b.parameters[key]
            )
            if declared is None and not clashes:
                continue
            resolution, winner = _precedence(a, b)
            if declared is not None:
                conflicts.append(
                    Conflict(
                        a.clause_id,
                        b.clause_id,
                        ConflictKind.DECLARED,
                        clashes[0] if clashes else None,
                        resolution,
                        winner,
                        declared,
                    )
                )
            else:
                conflicts.extend(
                    Conflict(
                        a.clause_id,
                        b.clause_id,
                        ConflictKind.PARAMETER_CLASH,
                        key,
                        resolution,
                        winner,
                    )
                    for key in clashes
                )
        return ResolvedPolicy(
            governing_date=governing_date,
            scope=scope,
            recorded_as_of=recorded_as_of,
            applicable=tuple(applicable),
            superseded=tuple(superseded),
            conflicts=tuple(conflicts),
            _by_id=self._by_id,
        )
