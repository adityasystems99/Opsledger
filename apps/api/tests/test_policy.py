"""Corpus lint, immutable history, effective dates, partial supersession and conflicts."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.enums import ConflictResolution
from app.policy.corpus import (
    ConflictDecl,
    CorpusError,
    DocumentSource,
    lint_corpus,
    load_corpus,
    parse_document,
)
from app.policy.ingest import PolicyHistoryError, ingest_corpus, load_clauses
from app.policy.temporal import (
    CaseScope,
    ConflictKind,
    ParameterStatus,
    PolicyResolver,
    governing_date_for,
    in_force,
)
from tests.conftest import rejected, scalar

DOCS = load_corpus()
RESOLVER = PolicyResolver(c for d in DOCS for c in d.clauses)
CLAUSES = {c.clause_id: c for c in RESOLVER.clauses}

HOME_CHANGE_OF_MIND = CaseScope(
    region="IN-METRO", tier="STANDARD", category="HOME", reason="CHANGE_OF_MIND"
)


def scope(**changes: str) -> CaseScope:
    return dataclasses.replace(HOME_CHANGE_OF_MIND, **changes)


def window(on: date, s: CaseScope = HOME_CHANGE_OF_MIND) -> tuple[object, str | None]:
    result = RESOLVER.resolve(on, s).parameter("return_window_days")
    assert result.status == ParameterStatus.RESOLVED
    return result.value, result.clause_id


# --- corpus ----------------------------------------------------------------------------------


def test_ten_documents_with_unique_section_identifiers() -> None:
    assert [d.document_id for d in DOCS] == [f"POL-{n:02d}" for n in range(1, 11)]
    ids = [c.clause_id for d in DOCS for c in d.clauses]
    assert len(ids) == len(set(ids))
    for d in DOCS:
        assert d.clauses
        assert all(c.section and c.clause_id == f"{d.document_id}-{c.section}" for c in d.clauses)


def test_every_clause_has_the_required_metadata() -> None:
    for d in DOCS:
        for c in d.clauses:
            assert c.document_id == d.document_id
            assert c.version >= 1
            assert c.effective_from is not None
            assert c.recorded_at.tzinfo is not None
            assert 0 <= c.priority <= 100
            assert c.region and c.tier
            assert c.content.strip()


def test_prose_states_every_parameter_the_rules_will_read() -> None:
    assert lint_corpus(DOCS) == []


NEW_CONFLICT = ConflictDecl(
    clause="POL-01-2.4", resolution=ConflictResolution.PRIORITY, note="added after recording"
)


def _with_clause(
    docs: list[DocumentSource], clause_id: str, **changes: object
) -> list[DocumentSource]:
    return [
        dataclasses.replace(
            d,
            clauses=tuple(
                dataclasses.replace(c, **changes) if c.clause_id == clause_id else c  # type: ignore[arg-type]
                for c in d.clauses
            ),
        )
        for d in docs
    ]


@pytest.mark.parametrize(
    ("clause_id", "changes", "expected"),
    [
        ("POL-01-2.1", {"parameters": {"return_window_days": 31}}, "not stated in text"),
        ("POL-07-2.3", {"parameters": {"restocking_fee_bps": 1500}}, "not stated in text"),
        ("POL-01-4.1", {"parameters": {"return_pickup_fee_amount": "990"}}, "not stated in text"),
        ("POL-01-2.2", {"supersedes": ("POL-99-1.1",)}, "unknown clause"),
        ("POL-01-2.1", {"supersedes": ("POL-01-A1.1",)}, "only supersede an older clause"),
    ],
)
def test_lint_catches_drift_and_broken_references(
    clause_id: str, changes: dict[str, object], expected: str
) -> None:
    errors = lint_corpus(_with_clause(DOCS, clause_id, **changes))
    assert any(expected in e for e in errors), errors


def test_parser_rejects_unknown_scope_values(tmp_path: object) -> None:
    from pathlib import Path

    path = Path(str(tmp_path)) / "POL-01-bad.md"
    path.write_text(
        "---\ndocument_id: POL-01\ntitle: T\nowner_team: T\nversions:\n"
        "  - {version: 1, label: a, kind: ORIGINAL, effective_from: 2025-01-01,\n"
        "     published_on: 2025-01-01, recorded_at: 2025-01-01T00:00:00Z,\n"
        "     summary: 'initial text'}\n"
        "---\n\n### POL-01-1.1 Heading\n<!-- clause: {region: MARS} -->\nText.\n",
        encoding="utf-8",
    )
    with pytest.raises(CorpusError, match="metadata invalid"):
        parse_document(path)


# --- effective dates and partial supersession ------------------------------------------------


def test_governing_date_is_the_order_date_in_india() -> None:
    assert governing_date_for(datetime(2026, 11, 30, 18, 29, tzinfo=UTC)) == date(2026, 11, 30)
    assert governing_date_for(datetime(2026, 11, 30, 18, 30, tzinfo=UTC)) == date(2026, 12, 1)
    with pytest.raises(ValueError, match="timezone-aware"):
        governing_date_for(datetime(2026, 12, 1))


@pytest.mark.parametrize(
    ("on", "days", "clause_id"),
    [
        (date(2025, 4, 1), 30, "POL-01-2.1"),  # first day of the policy
        (date(2026, 10, 14), 30, "POL-01-2.1"),
        (date(2026, 10, 15), 45, "POL-01-F1.1"),  # festive revision starts
        (date(2026, 11, 15), 45, "POL-01-F1.1"),
        (date(2026, 11, 16), 30, "POL-01-2.1"),  # effective_to is exclusive: old rule returns
        (date(2026, 11, 30), 30, "POL-01-2.1"),
        (date(2026, 12, 1), 15, "POL-01-A1.1"),  # addendum starts
        (date(2027, 6, 1), 15, "POL-01-A1.1"),
    ],
)
def test_return_window_boundaries(on: date, days: int, clause_id: str) -> None:
    assert window(on) == (days, clause_id)


def test_no_clause_applies_before_the_policy_existed() -> None:
    result = RESOLVER.resolve(date(2025, 3, 31), HOME_CHANGE_OF_MIND)
    assert result.parameter("return_window_days").status == ParameterStatus.ABSENT


def test_addendum_supersedes_only_section_2_1() -> None:
    after = RESOLVER.resolve(date(2026, 12, 5), HOME_CHANGE_OF_MIND)
    assert [(s.clause_id, s.superseded_by) for s in after.superseded] == [
        ("POL-01-2.1", "POL-01-A1.1")
    ]
    # The rest of the older policy remains in force.
    assert {"POL-01-1.1", "POL-01-3.1", "POL-01-3.2", "POL-01-4.1"} <= set(after.applicable_ids)
    assert "POL-01-2.1" not in after.applicable_ids
    electronics = RESOLVER.resolve(date(2026, 12, 5), scope(category="ELECTRONICS"))
    assert electronics.parameter("return_window_days").value == 7


def test_superseded_clause_still_governs_older_orders() -> None:
    assert in_force(CLAUSES["POL-01-2.1"], date(2026, 12, 5))  # never closed off
    before = RESOLVER.resolve(date(2026, 11, 28), HOME_CHANGE_OF_MIND)
    assert "POL-01-2.1" in before.applicable_ids
    assert before.superseded == ()


def test_transaction_time_query_hides_rules_not_yet_recorded() -> None:
    addendum_recorded = CLAUSES["POL-01-A1.1"].recorded_at
    before = RESOLVER.resolve(
        date(2026, 12, 5),
        HOME_CHANGE_OF_MIND,
        recorded_as_of=addendum_recorded - timedelta(seconds=1),
    )
    assert before.parameter("return_window_days").value == 30
    after = RESOLVER.resolve(
        date(2026, 12, 5), HOME_CHANGE_OF_MIND, recorded_as_of=addendum_recorded
    )
    assert after.parameter("return_window_days").value == 15


# --- conflicts -------------------------------------------------------------------------------


def test_damaged_perishable_conflict_is_unresolved_and_blocks_a_decision() -> None:
    result = RESOLVER.resolve(date(2026, 12, 18), scope(category="PERISHABLE", reason="DAMAGED"))
    assert result.has_unresolved_conflict
    (conflict,) = [c for c in result.conflicts if c.resolution == ConflictResolution.UNRESOLVED]
    assert {conflict.clause_a, conflict.clause_b} == {"POL-01-2.3", "POL-04-1.2"}
    assert conflict.kind == ConflictKind.DECLARED
    assert conflict.winner is None


def test_no_unresolved_conflict_for_an_ordinary_change_of_mind() -> None:
    result = RESOLVER.resolve(date(2026, 12, 18), HOME_CHANGE_OF_MIND)
    assert not result.has_unresolved_conflict


@pytest.mark.parametrize(
    ("case", "key", "value", "winner", "resolution"),
    [
        (scope(category="ELECTRONICS", tier="PLATINUM"), "return_window_days", 7, "POL-01-2.2",
         ConflictResolution.PRIORITY),
        (scope(tier="GOLD"), "return_pickup_fee_amount", "0", "POL-06-2.2",
         ConflictResolution.SPECIFICITY),
        (scope(region="IN-REMOTE", reason="DELAYED_DELIVERY"), "late_threshold_days", 5,
         "POL-05-2.1", ConflictResolution.SPECIFICITY),
    ],
)  # fmt: skip
def test_conflicts_are_resolved_by_precedence(
    case: CaseScope, key: str, value: object, winner: str, resolution: ConflictResolution
) -> None:
    result = RESOLVER.resolve(date(2026, 12, 18), case)
    parameter = result.parameter(key)
    assert (parameter.value, parameter.clause_id) == (value, winner)
    assert winner in parameter.contenders and len(parameter.contenders) >= 2
    assert any(c.winner == winner and c.resolution == resolution for c in result.conflicts)


def test_every_declared_conflict_is_detected_in_a_matching_case() -> None:
    cases = {
        ("POL-01-2.3", "POL-04-1.2"): scope(category="PERISHABLE", reason="DAMAGED"),
        ("POL-02-2.1", "POL-05-2.1"): scope(region="IN-REMOTE", reason="DELAYED_DELIVERY"),
        ("POL-01-2.2", "POL-06-2.1"): scope(category="ELECTRONICS", tier="PLATINUM"),
        ("POL-01-4.1", "POL-06-2.2"): scope(tier="GOLD"),
        ("POL-01-4.1", "POL-06-2.3"): scope(tier="PLATINUM"),
    }
    declared = RESOLVER.declared_conflicts()
    assert {tuple(sorted(pair)) for pair in declared} == set(cases)
    assert len(cases) >= 2
    for pair, case in cases.items():
        result = RESOLVER.resolve(date(2026, 12, 18), case)
        found = {tuple(sorted((c.clause_a, c.clause_b))): c for c in result.conflicts}
        assert pair in found, pair
        assert not found[pair].declared_mismatch, pair  # the written resolution matches the rules


def test_resolver_and_corpus_never_disagree_about_a_declared_resolution() -> None:
    for on in (date(2026, 9, 1), date(2026, 10, 20), date(2026, 12, 20)):
        for category in ("HOME", "ELECTRONICS", "PERISHABLE"):
            for tier in ("STANDARD", "GOLD", "PLATINUM"):
                for reason in ("CHANGE_OF_MIND", "DAMAGED", "DELAYED_DELIVERY"):
                    result = RESOLVER.resolve(on, CaseScope("IN-REMOTE", tier, category, reason))
                    assert not [c for c in result.conflicts if c.declared_mismatch]


def test_equal_priority_and_specificity_clash_is_unresolved_even_if_undeclared() -> None:
    a = dataclasses.replace(CLAUSES["POL-01-2.1"], clause_id="POL-01-9.1", supersedes=())
    b = dataclasses.replace(a, clause_id="POL-01-9.2", parameters={"return_window_days": 20})
    result = PolicyResolver([a, b]).resolve(date(2026, 9, 1), HOME_CHANGE_OF_MIND)
    assert result.has_unresolved_conflict
    assert result.parameter("return_window_days").status == ParameterStatus.UNRESOLVED
    assert result.conflicts[0].kind == ConflictKind.PARAMETER_CLASH


def test_a_regional_addendum_replaces_the_rule_only_in_its_region() -> None:
    remote_only = dataclasses.replace(
        CLAUSES["POL-01-A1.1"],
        clause_id="POL-01-Z1.1",
        section="Z1.1",
        region="IN-REMOTE",
        effective_from=date(2027, 1, 1),
        parameters={"return_window_days": 10},
        supersedes=("POL-01-A1.1",),
    )
    resolver = PolicyResolver([*CLAUSES.values(), remote_only])
    found = {
        region: resolver.resolve(date(2027, 2, 1), scope(region=region))
        .parameter("return_window_days")
        .value
        for region in ("IN-REMOTE", "IN-METRO")
    }
    assert found == {"IN-REMOTE": 10, "IN-METRO": 15}


def test_an_unresolved_conflict_leaves_no_parameter_resolved() -> None:
    """POL-10-2.5 escalates the whole case, so no part of it may look decided."""
    result = RESOLVER.resolve(date(2026, 12, 18), scope(category="PERISHABLE", reason="DAMAGED"))
    assert result.has_unresolved_conflict
    found = result.parameter("returnable")
    assert (found.status, found.value) == (ParameterStatus.UNRESOLVED, None)


def test_insufficient_evidence_rules_require_escalation() -> None:
    result = RESOLVER.resolve(date(2026, 12, 18), scope(reason="DAMAGED"))
    assert "POL-04-1.3" in result.applicable_ids
    assert "human review" in " ".join(CLAUSES["POL-04-1.3"].content.split())
    assert "escalated" in CLAUSES["POL-10-3.1"].content


# --- database: history is auditable and immutable --------------------------------------------


@pytest.mark.integration
def test_all_clauses_and_versions_are_recorded(db: Session) -> None:
    assert scalar(db, "SELECT count(*) FROM policy_documents") == 10
    assert scalar(db, "SELECT count(*) FROM policy_versions") == 12
    assert scalar(db, "SELECT count(*) FROM policy_clauses") == len(CLAUSES)
    assert scalar(db, "SELECT count(*) FROM policy_relationships") == 22
    versions = db.execute(
        text(
            "SELECT version_number, version_kind FROM policy_versions v JOIN policy_documents d "
            "ON d.id = v.policy_document_id WHERE d.document_id = 'POL-01' ORDER BY 1"
        )
    ).all()
    assert [tuple(r) for r in versions] == [(1, "ORIGINAL"), (2, "REVISION"), (3, "ADDENDUM")]


@pytest.mark.integration
def test_database_round_trip_preserves_every_clause(db: Session) -> None:
    loaded = {c.clause_id: c for c in load_clauses(db)}
    assert set(loaded) == set(CLAUSES)
    for clause_id, source in CLAUSES.items():
        stored = loaded[clause_id]
        assert stored.content == source.content
        assert stored.effective_from == source.effective_from
        assert stored.effective_to == source.effective_to
        assert stored.parameters == source.parameters
        assert set(stored.supersedes) == set(source.supersedes)
        assert {d.clause for d in stored.conflicts_with} == {
            d.clause for d in source.conflicts_with
        }


@pytest.mark.integration
def test_resolving_from_the_database_matches_resolving_from_the_files(db: Session) -> None:
    from_db = PolicyResolver(load_clauses(db))
    for on in (date(2026, 10, 20), date(2026, 12, 5)):
        assert (
            from_db.resolve(on, HOME_CHANGE_OF_MIND).applicable_ids
            == RESOLVER.resolve(on, HOME_CHANGE_OF_MIND).applicable_ids
        )


@pytest.mark.integration
def test_metadata_view_exposes_every_required_field(db: Session) -> None:
    row = (
        db.execute(text("SELECT * FROM policy_clause_metadata WHERE clause_id = 'POL-01-A1.1'"))
        .mappings()
        .one()
    )
    for column in (
        "document_id", "clause_id", "version", "section", "effective_from", "effective_to",
        "recorded_at", "supersedes", "priority", "region", "applicable_account_tier", "content",
    ):  # fmt: skip
        assert column in row, column
    assert row["supersedes"] == ["POL-01-2.1"]
    assert row["version"] == 3
    assert row["effective_from"] == date(2026, 12, 1)


@pytest.mark.integration
def test_ingesting_again_changes_nothing(db: Session) -> None:
    report = ingest_corpus(db, DOCS)
    assert (report.documents_created, report.versions_created, report.clauses_created) == (0, 0, 0)
    assert report.unchanged_clauses == len(CLAUSES)


@pytest.mark.integration
def test_editing_a_recorded_clause_is_refused(db: Session) -> None:
    edited = _with_clause(
        DOCS,
        "POL-01-2.1",
        content=CLAUSES["POL-01-2.1"].content.replace("30 days", "99 days"),
        parameters={"return_window_days": 99},
    )
    with pytest.raises(PolicyHistoryError, match="immutable"):
        ingest_corpus(db, edited)
    stored = scalar(db, "SELECT content FROM policy_clauses WHERE clause_id = 'POL-01-2.1'")
    assert "30 days" in str(stored)


@pytest.mark.integration
def test_database_refuses_to_update_or_delete_policy_history(migration_db: Session) -> None:
    for statement in (
        "UPDATE policy_clauses SET content = 'x' WHERE clause_id = 'POL-01-2.1'",
        "UPDATE policy_clauses SET effective_to = DATE '2026-12-01' WHERE clause_id = 'POL-01-2.1'",
        "DELETE FROM policy_clauses WHERE clause_id = 'POL-01-2.1'",
        "UPDATE policy_versions SET change_summary = 'x'",
        "DELETE FROM policy_relationships",
    ):
        with rejected(migration_db, "append-only"):
            migration_db.execute(text(statement))


@pytest.mark.integration
def test_a_new_version_can_be_added_without_touching_history(db: Session) -> None:
    """The supported way to change a rule: publish a new clause that supersedes the old."""
    pol01 = DOCS[0]
    base = pol01.clauses[0]
    newer_version = dataclasses.replace(
        pol01.versions[-1],
        number=4,
        label="Addendum B (test)",
        effective_from=date(2027, 1, 1),
        published_on=date(2026, 12, 28),
        recorded_at=datetime(2026, 12, 28, tzinfo=UTC),
    )
    newer = dataclasses.replace(
        base,
        clause_id="POL-01-B1.1",
        section="B1.1",
        version=4,
        effective_from=date(2027, 1, 1),
        recorded_at=newer_version.recorded_at,
        reason="CHANGE_OF_MIND",
        content="For orders placed on or after 1 January 2027 the window is 10 days.",
        parameters={"return_window_days": 10},
        supersedes=("POL-01-A1.1",),
    )
    updated = [
        dataclasses.replace(
            pol01, versions=(*pol01.versions, newer_version), clauses=(*pol01.clauses, newer)
        ),
        *DOCS[1:],
    ]
    report = ingest_corpus(db, updated)
    assert report.clauses_created == 1
    resolver = PolicyResolver(load_clauses(db))
    for on, days in ((date(2026, 12, 31), 15), (date(2027, 1, 1), 10), (date(2026, 9, 1), 30)):
        assert (
            resolver.resolve(on, HOME_CHANGE_OF_MIND).parameter("return_window_days").value == days
        )


@pytest.mark.integration
@pytest.mark.parametrize(
    "change",
    [
        {"supersedes": ("POL-01-2.1", "POL-01-2.2")},
        {"references": ("POL-01-2.4",)},
        {"conflicts_with": (NEW_CONFLICT,)},
    ],
    ids=["supersedes", "references", "conflicts_with"],
)
def test_a_recorded_clause_cannot_gain_a_relationship(
    db: Session, change: dict[str, object]
) -> None:
    """It would carry the old recorded date and change what past decisions resolve to."""
    clause = CLAUSES["POL-01-A1.1"]
    key, added = next(iter(change.items()))
    merged = tuple(dict.fromkeys((*getattr(clause, key), *added)))  # type: ignore[misc]
    before = scalar(db, "SELECT count(*) FROM policy_relationships")
    with pytest.raises(PolicyHistoryError, match="immutable"):
        ingest_corpus(db, _with_clause(DOCS, "POL-01-A1.1", **{key: merged}))
    assert scalar(db, "SELECT count(*) FROM policy_relationships") == before


def _without_addendum(docs: list[DocumentSource]) -> list[DocumentSource]:
    return [
        dataclasses.replace(
            d,
            versions=tuple(v for v in d.versions if v.number != 3),
            clauses=tuple(c for c in d.clauses if c.version != 3),
        )
        if d.document_id == "POL-01"
        else d
        for d in docs
    ]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("docs", "missing"),
    [
        (_without_addendum(DOCS), "POL-01-A1.1"),
        (_with_clause(DOCS, "POL-01-A1.1", supersedes=()), "POL-01-A1.1->POL-01-2.1"),
        (DOCS[:-1], "POL-10"),
    ],
    ids=["version", "relationship", "document"],
)
def test_recorded_history_cannot_be_dropped_from_the_files(
    db: Session, docs: list[DocumentSource], missing: str
) -> None:
    with pytest.raises(PolicyHistoryError, match=missing):
        ingest_corpus(db, docs)


@pytest.mark.integration
def test_clause_effective_range_is_enforced_by_the_database(db: Session) -> None:
    with rejected(db, "effective_range_valid"):
        db.execute(
            text(
                "INSERT INTO policy_clauses (clause_id, policy_document_id, policy_version_id, "
                "section, heading, content, content_sha256, effective_from, effective_to, "
                "recorded_at, priority, region, applicable_account_tier, product_category, "
                "refund_reason) SELECT 'POL-01-9.9', policy_document_id, policy_version_id, "
                "'9.9', 'h', 'c', content_sha256, DATE '2026-01-02', DATE '2026-01-01', now(), "
                "50, 'ALL', 'ALL', 'ALL', 'ALL' FROM policy_clauses LIMIT 1"
            )
        )
