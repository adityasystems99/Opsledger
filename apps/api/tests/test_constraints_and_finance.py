"""Foreign keys, check constraints, financial precision and the database-level money guards.

Each test tries a forbidden write against real PostgreSQL and expects the database to refuse
it. Having a row in these tables never authorises a refund; these guards are the last line
of defence behind the approval and eligibility logic of Phases 3 and 4.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import (
    ApprovalRequest,
    Customer,
    FinancialLedgerEntry,
    Order,
    OrderItem,
    PaymentRecord,
    RefundRequest,
    RefundTransaction,
    SecurityEvent,
    Shipment,
    ShipmentEvent,
    Workspace,
)
from app.domain.ids import stable_id
from app.seed.runner import purge_workspace
from app.seed.scenarios import TEMPLATE_SLUG
from tests.conftest import rejected, scalar

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


def workspace(db: Session) -> Workspace:
    return db.execute(select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)).scalar_one()


def order(db: Session, number: str) -> Order:
    return db.execute(select(Order).where(Order.order_number == number)).scalar_one()


def make_open_refund(db: Session, number: str = "ORD-1019") -> tuple[RefundRequest, PaymentRecord]:
    """A fresh refund request on an order with no refund history (not yet approved)."""
    o = order(db, number)
    payment = db.execute(select(PaymentRecord).where(PaymentRecord.order_id == o.id)).scalar_one()
    request = RefundRequest(
        workspace_id=o.workspace_id,
        request_number=f"RFD-TEST-{uuid.uuid4().hex[:8]}",
        order_id=o.id,
        payment_record_id=payment.id,
        reason="CHANGE_OF_MIND",
        status="ASSESSED",
        refund_method="ORIGINAL_METHOD",
        original_transaction_amount=payment.amount,
        requested_amount=Decimal("500.00"),
        eligible_amount=Decimal("400.00"),
        eligibility_assessed_at=NOW,
        approved_amount=None,
        requested_at=NOW,
    )
    db.add(request)
    db.flush()
    return request, payment


def approve(
    db: Session, request: RefundRequest, amount: str, status: str = "APPROVED"
) -> ApprovalRequest:
    request.approved_amount = Decimal(amount)
    approval = ApprovalRequest(
        workspace_id=request.workspace_id,
        refund_request_id=request.id,
        status=status,
        amount=Decimal(amount),
        quote_hash="a" * 64,
        requested_by="system:rules-engine",
        requested_at=NOW,
        expires_at=NOW + timedelta(hours=48),
        decided_by="reviewer:test" if status != "PENDING" else None,
        decided_at=NOW if status != "PENDING" else None,
    )
    db.add(approval)
    db.flush()
    return approval


def transaction(
    request: RefundRequest,
    payment: PaymentRecord,
    approval: ApprovalRequest,
    amount: str,
    *,
    state: str = "SUCCEEDED",
    key: str | None = None,
) -> RefundTransaction:
    done = state == "SUCCEEDED"
    return RefundTransaction(
        refund_request_id=request.id,
        approval_request_id=approval.id,
        order_id=request.order_id,
        payment_record_id=payment.id,
        idempotency_key=key or f"test-key-{uuid.uuid4().hex}",
        provider_reference=f"RFND-SIM-{uuid.uuid4().hex[:10]}" if done else None,
        amount=Decimal(amount),
        state=state,
        reconciliation_status="MATCHED" if done else "NOT_REQUIRED",
        attempt_count=1 if state != "CREATED" else 0,
        completed_at=NOW if done else None,
    )


# --- foreign keys ---------------------------------------------------------------------------


def test_order_item_must_reference_an_existing_order(db: Session) -> None:
    item = db.execute(select(OrderItem).limit(1)).scalar_one()
    with rejected(db, "foreign key"):
        db.add(
            OrderItem(
                order_id=uuid.uuid4(),
                line_number=9,
                product_snapshot_id=item.product_snapshot_id,
                quantity=1,
                unit_price=Decimal("1.00"),
                discount_amount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                line_total=Decimal("1.00"),
            )
        )


def test_order_cannot_belong_to_an_account_of_another_workspace(db: Session) -> None:
    o = order(db, "ORD-1019")
    other = Workspace(
        slug="other", kind="DEMO", business_date=NOW.date(), expires_at=NOW + timedelta(days=1)
    )
    db.add(other)
    db.flush()
    with rejected(db, "foreign key"):
        db.add(
            Order(
                workspace_id=other.id,
                order_number="ORD-X",
                account_id=o.account_id,  # account lives in the template workspace
                shipping_address_id=o.shipping_address_id,
                status="CONFIRMED",
                placed_at=NOW,
                subtotal_amount=Decimal("1.00"),
                discount_amount=Decimal("0.00"),
                shipping_amount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                total_amount=Decimal("1.00"),
            )
        )


def test_refund_request_payment_must_belong_to_the_same_order(db: Session) -> None:
    request, _ = make_open_refund(db, "ORD-1019")
    other_payment = db.execute(
        select(PaymentRecord).join(Order, Order.id == PaymentRecord.order_id)
        .where(Order.order_number == "ORD-1030")
    ).scalar_one()  # fmt: skip
    with rejected(db, "foreign key"):
        request.payment_record_id = other_payment.id


def test_complaint_order_must_belong_to_the_complaining_account(db: Session) -> None:
    with rejected(db, "foreign key"):
        db.execute(
            text(
                "UPDATE complaint_cases SET order_id = "
                "(SELECT id FROM orders WHERE order_number = 'ORD-1030') "
                "WHERE case_number = 'CASE-1003'"
            )
        )


def test_a_customer_with_order_history_cannot_be_deleted_piecemeal(db: Session) -> None:
    """Order history pins the shipping address. The supported delete is a workspace purge."""
    with rejected(db, "violates foreign key"):
        db.execute(text("DELETE FROM customers WHERE customer_ref = 'C07'"))


def test_workspace_purge_removes_every_workspace_row(migration_db: Session) -> None:
    assert purge_workspace(migration_db, TEMPLATE_SLUG)
    for table in (
        "customers", "customer_accounts", "addresses", "orders", "order_items", "shipments",
        "shipment_events", "payment_records", "refund_requests", "refund_transactions",
        "approval_requests", "approval_events", "transaction_events", "complaint_cases",
        "complaint_messages", "damage_claims", "claim_assessments", "financial_ledger_entries",
        "idempotency_records",
    ):  # fmt: skip
        assert scalar(migration_db, f"SELECT count(*) FROM {table}") == 0, table
    # Global policy history is not part of a workspace and survives.
    assert scalar(migration_db, "SELECT count(*) FROM policy_clauses") != 0


# --- check and unique constraints -----------------------------------------------------------


def test_order_total_must_equal_its_parts(db: Session) -> None:
    o = order(db, "ORD-1019")
    with rejected(db, "total_consistent"):
        o.total_amount = o.total_amount + Decimal("0.01")


def test_negative_money_is_rejected(db: Session) -> None:
    o = order(db, "ORD-1019")  # no refunds, so only the CHECK constraint is in play
    payment = db.execute(select(PaymentRecord).where(PaymentRecord.order_id == o.id)).scalar_one()
    with rejected(db, "amount_positive"):
        payment.amount = Decimal("-1.00")


def test_delivered_shipment_needs_a_delivery_time(db: Session) -> None:
    shipment = db.execute(select(Shipment).where(Shipment.status == "DELIVERED")).scalars().first()
    assert shipment is not None
    with rejected(db, "delivered_has_timestamp"):
        shipment.delivered_at = None


def test_unknown_status_values_are_rejected(db: Session) -> None:
    o = order(db, "ORD-1019")
    with rejected(db, "status_valid"):
        o.status = "TELEPORTED"


def test_customer_email_must_be_fictional(db: Session) -> None:
    ws = workspace(db)
    with rejected(db, "email_is_fictional"):
        db.add(
            Customer(
                workspace_id=ws.id,
                customer_ref="CX",
                full_name="Real Person",
                email="someone@gmail.com",
                phone="+91-00000-00000",
            )
        )


def test_duplicate_order_number_in_a_workspace_is_rejected(db: Session) -> None:
    o = order(db, "ORD-1019")
    with rejected(db, "uq_orders_workspace_id_order_number"):
        db.add(
            Order(
                workspace_id=o.workspace_id,
                order_number="ORD-1019",
                account_id=o.account_id,
                shipping_address_id=o.shipping_address_id,
                status="CONFIRMED",
                placed_at=NOW,
                subtotal_amount=Decimal("1.00"),
                discount_amount=Decimal("0.00"),
                shipping_amount=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                total_amount=Decimal("1.00"),
            )
        )


def test_only_one_order_per_chaos_scenario_per_workspace(db: Session) -> None:
    o = order(db, "ORD-1019")
    with rejected(db, "uq_orders_workspace_chaos_scenario"):
        o.chaos_scenario = "PROVIDER_503"  # ORD-CHAOS-503 already holds it


def test_customer_messages_cannot_be_marked_trusted(db: Session) -> None:
    with rejected(db, "customer_text_untrusted"):
        db.execute(
            text(
                "INSERT INTO complaint_messages (complaint_case_id, sequence, author_role, "
                "trust_level, body, sent_at) SELECT id, 99, 'CUSTOMER', 'STAFF', 'x', now() "
                "FROM complaint_cases LIMIT 1"
            )
        )


def test_tool_event_table_rejects_a_fourth_tool(db: Session) -> None:
    with rejected(db, "tool_name_is_exposed_tool"):
        db.execute(
            text(
                "INSERT INTO agent_tool_events (agent_trace_id, sequence, tool_name, arguments, "
                "status, started_at, ended_at, latency_ms) VALUES (gen_random_uuid(), 1, "
                "'delete_everything', '{}', 'SUCCEEDED', now(), now(), 0)"
            )
        )


# --- Decimal precision ----------------------------------------------------------------------


def test_money_round_trips_as_exact_decimal(db: Session) -> None:
    request, _ = make_open_refund(db)
    request.requested_amount = Decimal("0.07")
    request.eligible_amount = Decimal("0.03")
    db.flush()
    db.expire(request)
    assert request.requested_amount == Decimal("0.07")
    assert isinstance(request.requested_amount, Decimal)
    assert str(request.eligible_amount) == "0.03"


def test_sums_of_tenths_are_exact_in_the_database(db: Session) -> None:
    """0.1 + 0.2 is 0.30000000000000004 in binary floating point. Not here."""
    total = scalar(
        db, "SELECT sum(x) FROM (VALUES (0.1::numeric(14,2)), (0.2::numeric(14,2))) v(x)"
    )
    assert total == Decimal("0.30")
    assert Decimal("0.1") + Decimal("0.2") == Decimal("0.3")


def test_amounts_have_at_most_two_decimal_places(db: Session) -> None:
    request, _ = make_open_refund(db)
    request.requested_amount = Decimal("10.005")
    db.flush()
    db.expire(request)
    assert request.requested_amount == Decimal("10.01")  # database rounds half away from zero


def test_amounts_beyond_range_are_rejected(db: Session) -> None:
    request, _ = make_open_refund(db)
    with rejected(db, "numeric field overflow"):
        request.requested_amount = Decimal("1000000000000.00")


def test_order_amount_columns_load_as_decimal(db: Session) -> None:
    o = order(db, "ORD-1001")
    for value in (o.subtotal_amount, o.discount_amount, o.tax_amount, o.total_amount):
        assert isinstance(value, Decimal)
    assert (
        o.total_amount == o.subtotal_amount - o.discount_amount + o.shipping_amount + o.tax_amount
    )


# --- refund amount chain --------------------------------------------------------------------


def test_requested_amount_cannot_exceed_original_transaction(db: Session) -> None:
    request, payment = make_open_refund(db)
    with rejected(db, "requested_within_original"):
        request.requested_amount = payment.amount + Decimal("0.01")


def test_eligible_amount_cannot_exceed_original_transaction(db: Session) -> None:
    request, payment = make_open_refund(db)
    with rejected(db, "eligible_within_original"):
        request.eligible_amount = payment.amount + Decimal("0.01")


def test_approved_amount_cannot_exceed_eligible_amount(db: Session) -> None:
    request, _ = make_open_refund(db)
    with rejected(db, "approved_requires_and_within_eligible"):
        request.approved_amount = Decimal("400.01")


def test_approved_amount_requires_an_eligibility_assessment(db: Session) -> None:
    request, _ = make_open_refund(db)
    request.eligible_amount = None
    request.eligibility_assessed_at = None
    db.flush()
    with rejected(db, "approved_requires_and_within_eligible"):
        request.approved_amount = Decimal("1.00")


def test_executed_amount_cannot_be_set_by_hand(db: Session) -> None:
    """The trigger recomputes executed_amount from SUCCEEDED transactions: hand edits vanish."""
    request, _ = make_open_refund(db)
    request.executed_amount = Decimal("100.00")
    db.flush()
    db.expire(request)
    assert request.executed_amount == Decimal("0.00")


# --- refund transactions: approval and amount guards ---------------------------------------


def test_refund_transaction_needs_an_approved_approval(db: Session) -> None:
    request, payment = make_open_refund(db)
    pending = approve(db, request, "400.00", status="PENDING")
    with rejected(db, "needs an APPROVED approval"):
        db.add(transaction(request, payment, pending, "400.00"))


def test_rejected_approval_cannot_back_a_transaction(db: Session) -> None:
    request, payment = make_open_refund(db)
    rejected_approval = approve(db, request, "400.00", status="REJECTED")
    with rejected(db, "needs an APPROVED approval"):
        db.add(transaction(request, payment, rejected_approval, "400.00"))


def test_transaction_cannot_exceed_approved_amount(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "300.00")
    request.approved_amount = Decimal("400.00")
    db.flush()
    with rejected(db, "exceed the approved amount"):
        db.add(transaction(request, payment, approval, "300.01"))


def test_transactions_together_cannot_exceed_approved_amount(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "300.00")
    request.approved_amount = Decimal("400.00")
    db.flush()
    db.add(transaction(request, payment, approval, "250.00"))
    db.flush()
    with rejected(db, "exceed the approved amount"):
        db.add(transaction(request, payment, approval, "50.01"))


def test_transactions_cannot_exceed_the_original_payment(db: Session) -> None:
    """Two refund requests on one order, each within bounds, cannot together overpay."""
    first, payment = make_open_refund(db)
    second, _ = make_open_refund(db)
    full = payment.amount
    for request in (first, second):
        request.eligible_amount = full
    first_approval = approve(db, first, str(full))
    second_approval = approve(db, second, str(full))
    db.add(transaction(first, payment, first_approval, str(full)))
    db.flush()
    with rejected(db, "exceed the payment amount"):
        db.add(transaction(second, payment, second_approval, "0.01"))


def test_transaction_cannot_exceed_the_request_approved_amount(db: Session) -> None:
    """An approval row larger than the request's approved amount does not raise the limit."""
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    approval.amount = Decimal("400.00")
    request.approved_amount = Decimal("100.00")
    db.flush()
    with rejected(db, "exceed the request approved amount"):
        db.add(transaction(request, payment, approval, "100.01"))


@pytest.mark.parametrize("limit", ["request", "approval", "payment"])
def test_a_limit_cannot_be_lowered_below_money_already_committed(db: Session, limit: str) -> None:
    """Otherwise a provider success could no longer be recorded as SUCCEEDED."""
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    in_flight = transaction(request, payment, approval, "300.00", state="SUBMITTED")
    db.add(in_flight)
    db.flush()

    with rejected(db, "already committed"):
        if limit == "request":
            request.approved_amount = Decimal("299.99")
        elif limit == "approval":
            approval.amount = Decimal("299.99")
        else:
            payment.amount = Decimal("299.99")

    # Lowering to exactly the committed amount is fine, and the success can still be recorded.
    request.approved_amount = Decimal("300.00")
    approval.amount = Decimal("300.00")
    db.flush()
    in_flight.state = "SUCCEEDED"
    in_flight.reconciliation_status = "MATCHED"
    in_flight.provider_reference = "RFND-SIM-LIMIT"
    in_flight.completed_at = NOW
    db.flush()
    db.refresh(request)
    assert request.executed_amount == Decimal("300.00")


def test_approval_from_another_refund_request_is_rejected(db: Session) -> None:
    request, payment = make_open_refund(db, "ORD-1019")
    other, _ = make_open_refund(db, "ORD-1030")
    other_approval = approve(db, other, "400.00")
    approve(db, request, "400.00")
    with rejected(db, "foreign key"):
        db.add(transaction(request, payment, other_approval, "100.00"))


def test_idempotency_key_is_unique(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    db.add(transaction(request, payment, approval, "100.00", key="same-key-0123456789"))
    db.flush()
    with rejected(db, "uq_refund_transactions_idempotency_key"):
        db.add(transaction(request, payment, approval, "100.00", key="same-key-0123456789"))


def test_only_one_transaction_in_flight_per_refund_request(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    db.add(transaction(request, payment, approval, "100.00", state="SUBMITTED"))
    db.flush()
    with rejected(db, "uq_refund_transactions_one_in_flight"):
        db.add(transaction(request, payment, approval, "100.00", state="SUBMITTED"))


def test_provider_reference_is_unique(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    first = transaction(request, payment, approval, "100.00")
    second = transaction(request, payment, approval, "100.00")
    second.provider_reference = first.provider_reference
    db.add(first)
    db.flush()
    with rejected(db, "uq_refund_transactions_provider_provider_reference"):
        db.add(second)


def test_executed_amount_follows_succeeded_transactions(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    db.add(transaction(request, payment, approval, "150.00"))
    db.add(transaction(request, payment, approval, "100.00"))
    db.flush()
    db.expire(request)
    assert request.executed_amount == Decimal("250.00")
    assert request.approved_amount == Decimal("400.00")


def test_failed_transaction_does_not_count_as_executed(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    failed = transaction(request, payment, approval, "400.00", state="FAILED")
    failed.reconciliation_status = "NOT_REQUIRED"
    db.add(failed)
    db.flush()
    db.expire(request)
    assert request.executed_amount == Decimal("0.00")


def test_unknown_outcome_must_be_marked_for_reconciliation(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    unknown = transaction(request, payment, approval, "400.00", state="UNKNOWN")
    unknown.reconciliation_status = "MATCHED"
    with rejected(db, "unknown_needs_reconciliation"):
        db.add(unknown)


def test_succeeded_transaction_needs_a_provider_reference(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    succeeded = transaction(request, payment, approval, "100.00")
    succeeded.provider_reference = None
    with rejected(db, "succeeded_has_reference"):
        db.add(succeeded)


def test_request_status_executed_requires_full_execution(db: Session) -> None:
    request, _ = make_open_refund(db)
    approve(db, request, "400.00")
    with rejected(db, "executed_status_matches_amount"):
        request.status = "EXECUTED"


def test_only_one_open_approval_per_refund_request(db: Session) -> None:
    request, _ = make_open_refund(db)
    approve(db, request, "400.00", status="PENDING")
    with rejected(db, "uq_approval_requests_one_open_per_refund"):
        approve(db, request, "400.00", status="PENDING")


def test_approvals_must_record_who_decided(db: Session) -> None:
    request, _ = make_open_refund(db)
    approval = approve(db, request, "400.00")
    with rejected(db, "decision_recorded_iff_decided"):
        approval.decided_by = None


def test_agents_cannot_record_an_approval_decision(db: Session) -> None:
    approval = db.execute(select(ApprovalRequest).limit(1)).scalar_one()
    with rejected(db, "only_reviewer_decides"):
        db.execute(
            text(
                "INSERT INTO approval_events (approval_request_id, sequence, event_type, "
                "actor_type, actor_id, occurred_at) VALUES (:id, 99, 'APPROVED', 'AGENT', "
                "'model', now())"
            ),
            {"id": approval.id},
        )


# --- ledger ---------------------------------------------------------------------------------


def _ledger_entry(
    o: Order, payment: PaymentRecord, journal: uuid.UUID, direction: str, amount: str
) -> FinancialLedgerEntry:
    return FinancialLedgerEntry(
        workspace_id=o.workspace_id,
        journal_id=journal,
        order_id=o.id,
        payment_record_id=payment.id,
        entry_type="PAYMENT_CAPTURED",
        account_code="PROVIDER_CLEARING" if direction == "DEBIT" else "SALES_RECEIPTS",
        direction=direction,
        amount=Decimal(amount),
        occurred_at=NOW,
        description="test",
    )


def test_unbalanced_ledger_journal_is_rejected_at_commit(db: Session) -> None:
    o = order(db, "ORD-1019")
    payment = db.execute(select(PaymentRecord).where(PaymentRecord.order_id == o.id)).scalar_one()
    journal = uuid.uuid4()
    db.add(_ledger_entry(o, payment, journal, "DEBIT", "100.00"))
    db.add(_ledger_entry(o, payment, journal, "CREDIT", "99.99"))
    db.flush()
    with pytest.raises(Exception, match="does not balance"):
        db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    db.rollback()


def test_balanced_ledger_journal_is_accepted(db: Session) -> None:
    o = order(db, "ORD-1019")
    payment = db.execute(select(PaymentRecord).where(PaymentRecord.order_id == o.id)).scalar_one()
    journal = uuid.uuid4()
    db.add(_ledger_entry(o, payment, journal, "DEBIT", "100.00"))
    db.add(_ledger_entry(o, payment, journal, "CREDIT", "100.00"))
    db.flush()
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_every_seeded_journal_balances_to_the_paisa(db: Session) -> None:
    rows = db.execute(
        text(
            "SELECT journal_id, sum(CASE direction WHEN 'DEBIT' THEN amount ELSE -amount END) "
            "FROM financial_ledger_entries GROUP BY journal_id"
        )
    ).all()
    assert rows
    assert {balance for _, balance in rows} == {Decimal("0.00")}


def test_seeded_ledger_matches_payments_and_refunds(db: Session) -> None:
    captured = scalar(
        db,
        "SELECT coalesce(sum(amount), 0) FROM financial_ledger_entries "
        "WHERE entry_type = 'PAYMENT_CAPTURED' AND direction = 'CREDIT'",
    )
    paid = scalar(db, "SELECT sum(amount) FROM payment_records WHERE status = 'CAPTURED'")
    assert captured == paid
    refunded = scalar(
        db,
        "SELECT sum(amount) FROM financial_ledger_entries "
        "WHERE entry_type = 'REFUND_EXECUTED' AND direction = 'DEBIT'",
    )
    assert refunded == scalar(db, "SELECT sum(executed_amount) FROM refund_requests")


# --- append-only tables ---------------------------------------------------------------------


def test_shipment_events_cannot_be_updated_or_deleted(migration_db: Session) -> None:
    event = migration_db.execute(select(ShipmentEvent).limit(1)).scalar_one()
    with rejected(migration_db, "append-only"):
        event.description = "edited"
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("DELETE FROM shipment_events WHERE id = :id"), {"id": event.id})


def test_ledger_entries_cannot_be_updated_or_deleted(migration_db: Session) -> None:
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("UPDATE financial_ledger_entries SET amount = amount + 1"))
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("DELETE FROM financial_ledger_entries"))


def test_truncate_is_blocked_on_append_only_tables(migration_db: Session) -> None:
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("TRUNCATE audit_events"))


def test_audit_and_security_events_are_append_only(migration_db: Session) -> None:
    ws = workspace(migration_db)
    migration_db.add(
        SecurityEvent(
            workspace_id=ws.id,
            event_type="PROMPT_INJECTION_SUSPECTED",
            severity="HIGH",
            source_type="orders.customer_notes",
            source_ref="ORD-1040",
            detector="test",
            detected_at=NOW,
        )
    )
    migration_db.flush()
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("UPDATE audit_events SET actor_id = 'someone-else'"))
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("DELETE FROM security_events"))
    with rejected(migration_db, "append-only"):
        migration_db.execute(text("UPDATE security_events SET severity = 'INFO'"))


def test_workspace_purge_cannot_cascade_delete_security_events(migration_db: Session) -> None:
    ws = workspace(migration_db)
    migration_db.add(
        SecurityEvent(
            workspace_id=ws.id,
            event_type="PROMPT_INJECTION_SUSPECTED",
            severity="HIGH",
            source_type="orders.customer_notes",
            source_ref="ORD-1040",
            detector="test",
            detected_at=NOW,
        )
    )
    migration_db.flush()
    with rejected(migration_db, "foreign key constraint"):
        purge_workspace(migration_db, ws.slug)


def test_seeded_reference_data_is_stable_uuid5(db: Session) -> None:
    o = order(db, "ORD-1001")
    ws = workspace(db)
    assert o.id == stable_id("order", ws.slug, "ORD-1001")
