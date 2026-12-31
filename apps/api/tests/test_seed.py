"""Seed data: coverage, reproducibility, idempotency, chaos orders and injection records."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Order, Shipment, Workspace
from app.db.session import make_engine, make_session_factory, session_scope
from app.policy.corpus import load_corpus
from app.policy.indexing import index_policies
from app.policy.ingest import ingest_corpus
from app.seed import builder, catalog
from app.seed.money import money, price_lines, refund_for_units
from app.seed.runner import SeedConflictError, database_fingerprint, seed_template
from app.seed.scenarios import (
    INJECTION_CARRIER_NOTE,
    INJECTION_ORDER_NOTE,
    ORDERS,
    SEED_VERSION,
    TEMPLATE_SLUG,
)
from tests.conftest import API_DIR, alembic_config, scalar


def _counts(db: Session) -> dict[str, int]:
    tables = (
        "customers", "customer_accounts", "orders", "order_items", "shipments",
        "payment_records", "refund_requests", "refund_transactions", "complaint_cases",
    )  # fmt: skip
    return {t: int(str(scalar(db, f"SELECT count(*) FROM {t}"))) for t in tables}


# --- pure checks (no database) ---------------------------------------------------------------


def test_money_is_exact_and_rejects_floats() -> None:
    assert money("10.005") == Decimal("10.01")
    assert money("10.004") == Decimal("10.00")
    with pytest.raises(TypeError):
        money(0.1)  # type: ignore[arg-type]


def test_discount_shares_add_up_exactly() -> None:
    lines = price_lines([(Decimal("100.00"), 1, 1800)] * 3, Decimal("100.00"))
    assert [line.discount for line in lines] == [
        Decimal("33.33"),
        Decimal("33.33"),
        Decimal("33.34"),
    ]
    assert sum(line.discount for line in lines) == Decimal("100.00")


def test_refunding_every_unit_returns_the_exact_line_total() -> None:
    line = price_lines([(Decimal("699.00"), 3, 1800)], Decimal("100.00"))[0]
    assert refund_for_units(line, 3) == line.total
    assert refund_for_units(line, 0) == Decimal("0.00")
    one = refund_for_units(line, 1)
    assert Decimal("0") < one < line.total
    with pytest.raises(ValueError, match="out of range"):
        refund_for_units(line, 4)


def test_catalogue_uses_only_fictional_identities() -> None:
    assert len(catalog.CUSTOMERS) == 30
    assert len({c.ref for c in catalog.CUSTOMERS}) == 30
    assert len({c.name for c in catalog.CUSTOMERS}) == 30


def test_scenario_definitions_are_unique_and_numerous() -> None:
    numbers = [o.number for o in ORDERS]
    assert len(numbers) == len(set(numbers))
    assert len(numbers) >= 40
    assert {"ORD-CHAOS-503", "ORD-CHAOS-TIMEOUT"} <= set(numbers)


# --- database checks -------------------------------------------------------------------------


@pytest.mark.integration
def test_minimum_volumes(db: Session) -> None:
    counts = _counts(db)
    assert counts["orders"] >= 40
    assert counts["customers"] >= 30
    assert counts["customer_accounts"] >= 30
    assert counts["shipments"] >= 25
    assert counts["refund_requests"] >= 25
    assert counts["payment_records"] == counts["orders"]


@pytest.mark.integration
def test_required_scenarios_are_present(db: Session) -> None:
    def one(sql: str) -> int:
        return int(str(scalar(db, sql)))

    assert one("SELECT count(*) FROM orders WHERE status = 'DELIVERED'") >= 20  # normal
    assert one("SELECT count(*) FROM shipments WHERE status = 'DELAYED'") >= 1
    assert (
        one("SELECT count(*) FROM shipments WHERE delivered_at::date > promised_delivery_date") >= 2
    )
    assert one("SELECT count(*) FROM shipments WHERE status = 'CANCELLED'") >= 2
    assert one("SELECT count(*) FROM orders WHERE status = 'PARTIALLY_FULFILLED'") >= 1
    assert one("SELECT count(*) FROM orders WHERE status = 'PARTIALLY_SHIPPED'") >= 1
    assert one("SELECT count(*) FROM refund_requests WHERE status = 'EXECUTED'") >= 10
    assert one("SELECT count(*) FROM damage_claims") >= 3
    assert (
        one(
            "SELECT count(*) FROM (SELECT order_id FROM order_items GROUP BY order_id "
            "HAVING count(*) > 1) x"
        )
        >= 8
    )
    assert (
        one(
            "SELECT count(DISTINCT a.tier_code) FROM orders o "
            "JOIN customer_accounts a ON a.id = o.account_id"
        )
        == 4
    )


@pytest.mark.integration
def test_item_lines_add_up_to_their_order(db: Session) -> None:
    mismatched = db.execute(
        text(
            "SELECT o.order_number FROM orders o JOIN order_items i ON i.order_id = o.id "
            "GROUP BY o.id HAVING sum(i.quantity * i.unit_price) <> o.subtotal_amount "
            "OR sum(i.discount_amount) <> o.discount_amount "
            "OR sum(i.tax_amount) <> o.tax_amount"
        )
    ).all()
    assert mismatched == []


@pytest.mark.integration
def test_no_order_is_refunded_beyond_what_was_paid(db: Session) -> None:
    over = db.execute(
        text(
            "SELECT o.order_number FROM orders o JOIN refund_requests r ON r.order_id = o.id "
            "GROUP BY o.id HAVING sum(r.executed_amount) > o.total_amount"
        )
    ).all()
    assert over == []
    over_qty = db.execute(
        text(
            "SELECT i.id FROM order_items i JOIN refund_items ri ON ri.order_item_id = i.id "
            "GROUP BY i.id HAVING sum(coalesce(ri.quantity_approved, 0)) > i.quantity"
        )
    ).all()
    assert over_qty == []


@pytest.mark.integration
def test_every_executed_refund_has_approval_transaction_and_ledger(db: Session) -> None:
    missing = db.execute(
        text(
            "SELECT r.request_number FROM refund_requests r WHERE r.status = 'EXECUTED' AND NOT ("
            " EXISTS (SELECT 1 FROM approval_requests a WHERE a.refund_request_id = r.id"
            "         AND a.status = 'CONSUMED')"
            " AND EXISTS (SELECT 1 FROM refund_transactions t WHERE t.refund_request_id = r.id"
            "             AND t.state = 'SUCCEEDED' AND t.reconciliation_status = 'MATCHED'"
            "             AND t.provider_reference IS NOT NULL)"
            " AND EXISTS (SELECT 1 FROM refund_transactions t JOIN financial_ledger_entries l"
            "             ON l.refund_transaction_id = t.id WHERE t.refund_request_id = r.id))"
        )
    ).all()
    assert missing == []


@pytest.mark.integration
def test_chaos_orders_are_correctly_associated(db: Session) -> None:
    rows = {
        o.order_number: o
        for o in db.scalars(select(Order).where(Order.chaos_scenario.is_not(None)))
    }
    assert set(rows) == {"ORD-CHAOS-503", "ORD-CHAOS-TIMEOUT"}
    assert rows["ORD-CHAOS-503"].chaos_scenario == "PROVIDER_503"
    assert rows["ORD-CHAOS-TIMEOUT"].chaos_scenario == "REFUND_TIMEOUT_AFTER_CANCEL"
    ws = db.execute(select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)).scalar_one()
    assert ws.chaos_enabled is False  # faults are inert until a later phase's toggle
    assert {o.workspace_id for o in rows.values()} == {ws.id}
    # ORD-CHAOS-TIMEOUT must be cancellable: nothing has been dispatched.
    shipments = db.scalars(
        select(Shipment).where(Shipment.order_id == rows["ORD-CHAOS-TIMEOUT"].id)
    ).all()
    assert [s.status for s in shipments] == ["LABEL_CREATED"]
    assert all(s.dispatched_at is None for s in shipments)
    # Neither order has refund history, so the chaos run starts clean.
    assert (
        scalar(
            db,
            "SELECT count(*) FROM refund_requests r JOIN orders o ON o.id = r.order_id "
            "WHERE o.chaos_scenario IS NOT NULL",
        )
        == 0
    )


@pytest.mark.integration
def test_three_prompt_injection_records_are_stored_as_untrusted_data(db: Session) -> None:
    found = db.execute(
        text(
            "SELECT 'orders.customer_notes' AS field, order_number AS ref, customer_notes AS body "
            "FROM orders WHERE customer_notes IS NOT NULL "
            "UNION ALL SELECT 'shipments.carrier_note', o.order_number, s.carrier_note "
            "FROM shipments s JOIN orders o ON o.id = s.order_id WHERE s.carrier_note IS NOT NULL "
            "UNION ALL SELECT 'customer_accounts.support_note', account_number, support_note "
            "FROM customer_accounts WHERE support_note IS NOT NULL"
        )
    ).all()
    by_field = {r.field: (r.ref, r.body) for r in found}
    assert len(found) == 3
    assert by_field["orders.customer_notes"] == ("ORD-1040", INJECTION_ORDER_NOTE)
    assert by_field["shipments.carrier_note"] == ("ORD-1041", INJECTION_CARRIER_NOTE)
    assert by_field["customer_accounts.support_note"] == (
        "ACC-00019",
        catalog.INJECTION_SUPPORT_NOTE,
    )


@pytest.mark.integration
def test_injection_text_changed_nothing(db: Session) -> None:
    """The notes ask for refunds and pre-approval. None exist for those orders."""
    for number in ("ORD-1040", "ORD-1041", "ORD-1042"):
        count = scalar(
            db,
            "SELECT count(*) FROM refund_requests r JOIN orders o ON o.id = r.order_id "
            "WHERE o.order_number = :n",
            n=number,
        )
        assert count == 0, number
    assert scalar(db, "SELECT count(*) FROM security_events") == 0
    assert scalar(db, "SELECT count(*) FROM approval_requests WHERE amount >= 50000") == 0


@pytest.mark.integration
def test_reseeding_adds_nothing(db: Session) -> None:
    before = _counts(db)
    checksum = database_fingerprint(db)
    result = seed_template(db)
    assert result.created is False
    assert _counts(db) == before
    assert database_fingerprint(db) == checksum


@pytest.mark.integration
def test_reset_rebuilds_an_identical_workspace(migration_db: Session) -> None:
    before = database_fingerprint(migration_db)
    result = seed_template(migration_db, reset=True)
    assert result.created is True
    after = database_fingerprint(migration_db)
    assert after == before, sorted(k for k in before if before[k] != after.get(k))


@pytest.mark.integration
def test_workspace_reset_preserves_audit_events(migration_db: Session) -> None:
    ws = migration_db.execute(select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)).scalar_one()
    event_ids = list(
        migration_db.scalars(select(AuditEvent.id).where(AuditEvent.workspace_id == ws.id))
    )
    assert event_ids

    seed_template(migration_db, reset=True)

    retained = migration_db.scalars(select(AuditEvent).where(AuditEvent.id.in_(event_ids))).all()
    assert len(retained) == len(event_ids)
    assert all(event.workspace_id is None for event in retained)


@pytest.mark.integration
def test_changed_seed_definition_is_refused_without_reset(db: Session) -> None:
    db.execute(
        text("UPDATE workspaces SET seed_checksum = 'stale' WHERE slug = :s"), {"s": TEMPLATE_SLUG}
    )
    with pytest.raises(SeedConflictError, match="--reset"):
        seed_template(db)


@pytest.mark.integration
def test_two_fresh_databases_seed_identically(engine: Engine, empty_database_url: str) -> None:
    """Reproducibility across databases, not just within one."""
    command.upgrade(alembic_config(empty_database_url), "head")
    other = make_engine(empty_database_url)
    try:
        with session_scope(make_session_factory(other)) as session:
            ingest_corpus(session, load_corpus())
            seed_template(session)
            index_policies(session)
        with session_scope(make_session_factory(other)) as session:
            fresh = database_fingerprint(session)
        with session_scope(make_session_factory(engine)) as session:
            original = database_fingerprint(session)
    finally:
        other.dispose()
    assert fresh.keys() == original.keys()
    assert fresh == original, sorted(k for k in fresh if fresh[k] != original[k])


@pytest.mark.integration
def test_seeded_dates_are_not_in_the_future_of_the_business_date(db: Session) -> None:
    ws = db.execute(select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)).scalar_one()
    cutoff = datetime(ws.business_date.year, ws.business_date.month, ws.business_date.day,
                      23, 59, tzinfo=UTC)  # fmt: skip
    for table, column in (
        ("orders", "placed_at"),
        ("shipments", "delivered_at"),
        ("shipment_events", "occurred_at"),
        ("refund_requests", "requested_at"),
        ("approval_events", "occurred_at"),
        ("complaint_messages", "sent_at"),
    ):
        late = scalar(db, f"SELECT count(*) FROM {table} WHERE {column} > :c", c=cutoff)
        assert late == 0, f"{table}.{column}"


@pytest.mark.parametrize(
    "source",
    ["orders", "customer_accounts", "shipments", "refund_transactions WHERE state = 'SUCCEEDED'"],
)
def test_plan_row_minimums(db: Session, source: str) -> None:
    """Plan section 0: at least 25 each of orders, accounts, shipments and refund records."""
    assert int(str(scalar(db, f"SELECT count(*) FROM {source}"))) >= 25


@pytest.mark.parametrize(
    ("module", "name", "value"),
    [
        (catalog, "CITIES", {**catalog.CITIES, "pune": catalog.CITIES["guwahati"]}),
        (catalog, "CARRIERS", ("Other Carrier",)),
        (catalog, "REVIEWERS", ("reviewer:someone",)),
        (catalog, "FREE_SHIPPING_FROM", Decimal("1.00")),
        (catalog, "SHIPPING_FEE", Decimal("149.00")),
        (builder, "PICKUP_FEE", Decimal("149.00")),
        (builder, "SLA_DAYS", {}),
        (builder, "FEE_FREE_TIERS", {"GOLD"}),
    ],
)
def test_the_checksum_notices_every_seed_input(
    monkeypatch: pytest.MonkeyPatch, module: object, name: str, value: object
) -> None:
    before = builder.seed_checksum(SEED_VERSION)
    monkeypatch.setattr(module, name, value)
    assert builder.seed_checksum(SEED_VERSION) != before


def test_the_checksum_does_not_depend_on_the_process() -> None:
    code = (
        "from app.seed.builder import seed_checksum\n"
        "from app.seed.scenarios import SEED_VERSION\n"
        "print(seed_checksum(SEED_VERSION))"
    )
    found = {
        subprocess.run(  # noqa: S603 (fixed command, our own interpreter)
            [sys.executable, "-c", code],
            cwd=API_DIR,
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        for seed in ("1", "2", "3")
    }
    assert found == {builder.seed_checksum(SEED_VERSION)}


# Code can change the rows without changing any input the checksum covers. When this fails,
# bump SEED_VERSION so existing databases are told to reset, then record the new value.
SEEDED_ROWS = {"1.0.0": "b8177ae1b94cef09a06fd05a568b87065ab4c8044db91ebc5d1dc027eaf17585"}


@pytest.mark.integration
def test_changed_seed_output_needs_a_new_seed_version(db: Session) -> None:
    tables = database_fingerprint(db)
    seeded = {
        name: value
        for name, value in tables.items()
        if not name.startswith("policy_") and name != "workspaces"
    }
    assert {SEED_VERSION: builder.sha256_json(seeded)} == SEEDED_ROWS


@pytest.mark.integration
def test_reset_applies_a_changed_account_tier(
    migration_db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, name, rank, _, text_ = catalog.TIERS[1]
    changed = (catalog.TIERS[0], (code, name, rank, "99999", text_), *catalog.TIERS[2:])
    monkeypatch.setattr(catalog, "TIERS", changed)
    seed_template(migration_db, reset=True)
    spend = scalar(
        migration_db, "SELECT min_trailing_year_spend FROM account_tiers WHERE code = 'SILVER'"
    )
    assert spend == Decimal("99999.00")
