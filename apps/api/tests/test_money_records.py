"""Recorded money cannot be rewritten to make room for a second refund.

Each test is a forbidden write that the guards of migrations 0007 to 0010 accepted.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import Numeric, select, text
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    ApprovalRequest,
    FinancialLedgerEntry,
    PaymentRecord,
    RefundItem,
    RefundRequest,
    RefundTransaction,
)
from app.db.session import make_engine, make_session_factory
from app.domain.ids import stable_id
from tests.conftest import alembic_config, rejected, scalar
from tests.test_constraints_and_finance import NOW, approve, make_open_refund, order, transaction

pytestmark = pytest.mark.integration


def paid_refund(
    db: Session, number: str = "ORD-1019", *, state: str = "SUCCEEDED"
) -> tuple[RefundRequest, PaymentRecord, ApprovalRequest, RefundTransaction]:
    request, payment = make_open_refund(db, number)
    approval = approve(db, request, "400.00")
    txn = transaction(request, payment, approval, "400.00", state=state)
    db.add(txn)
    db.flush()
    return request, payment, approval, txn


# --- a recorded transaction is final ---------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        "amount = 0.01",
        "state = 'FAILED'",
        "state = 'CREATED', attempt_count = 0",
        "provider_reference = 'RFND-SIM-OTHER'",
    ],
)
def test_a_succeeded_refund_cannot_be_rewritten(db: Session, change: str) -> None:
    *_, txn = paid_refund(db)
    with rejected(db, "fixed once recorded|succeeded refund is final"):
        db.execute(text(f"UPDATE refund_transactions SET {change} WHERE id = :id"), {"id": txn.id})


@pytest.mark.parametrize("state", ["SUCCEEDED", "SUBMITTED", "FAILED"])
def test_a_refund_transaction_cannot_be_deleted(db: Session, state: str) -> None:
    *_, txn = paid_refund(db, state=state)
    with rejected(db, "cannot be deleted"):
        db.execute(text("DELETE FROM refund_transactions WHERE id = :id"), {"id": txn.id})


def test_a_transaction_cannot_be_moved_to_another_refund_request(db: Session) -> None:
    *_, txn = paid_refund(db)
    other, _ = make_open_refund(db, "ORD-1030")
    with rejected(db, "fixed once recorded"):
        db.execute(
            text(
                "UPDATE refund_transactions SET refund_request_id = :request, "
                "order_id = :order WHERE id = :id"
            ),
            {"request": other.id, "order": other.order_id, "id": txn.id},
        )


def test_an_in_flight_refund_can_still_be_resolved(db: Session) -> None:
    request, _, _, txn = paid_refund(db, state="SUBMITTED")
    txn.state = "SUCCEEDED"
    txn.reconciliation_status = "MATCHED"
    txn.provider_reference = "RFND-SIM-RESOLVED"
    txn.completed_at = NOW
    db.flush()
    db.refresh(request)
    assert request.executed_amount == Decimal("400.00")


# --- NaN passes every comparison, so it is refused outright ----------------------------------


def test_every_money_column_refuses_nan(db: Session) -> None:
    missing = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if not isinstance(column.type, Numeric):
                continue
            definitions = db.scalars(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid = CAST(:table AS regclass) AND contype = 'c'"
                ),
                {"table": table.name},
            ).all()
            if not any(column.name in d and "'NaN'" in d for d in definitions):
                missing.append(f"{table.name}.{column.name}")
    assert missing == []


def test_a_nan_payment_amount_is_rejected(db: Session) -> None:
    _, payment = make_open_refund(db)
    with rejected(db, "not_nan"):
        db.execute(
            text("UPDATE payment_records SET amount = 'NaN' WHERE id = :id"), {"id": payment.id}
        )


# --- the payment and the approval behind a refund --------------------------------------------


@pytest.mark.parametrize("status", ["FAILED", "VOIDED", "AUTHORIZED"])
def test_nothing_is_refunded_against_money_never_captured(db: Session, status: str) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    db.execute(
        text("UPDATE payment_records SET status = :s WHERE id = :id"),
        {"s": status, "id": payment.id},
    )
    with rejected(db, "captured payment"):
        db.add(transaction(request, payment, approval, "400.00"))


def test_a_refunded_payment_cannot_stop_being_captured(db: Session) -> None:
    _, payment, _, _ = paid_refund(db)
    with rejected(db, "has live refund transactions"):
        db.execute(
            text("UPDATE payment_records SET status = 'VOIDED' WHERE id = :id"), {"id": payment.id}
        )


def test_an_approval_behind_a_refund_cannot_be_rejected_afterwards(db: Session) -> None:
    _, _, approval, _ = paid_refund(db)
    with rejected(db, "has live refund transactions"):
        db.execute(
            text("UPDATE approval_requests SET status = 'REJECTED' WHERE id = :id"),
            {"id": approval.id},
        )


def test_a_failed_attempt_cannot_be_revived_under_a_rejected_approval(db: Session) -> None:
    _, _, approval, txn = paid_refund(db, state="FAILED")
    approval.status = "REJECTED"
    db.flush()
    with rejected(db, "APPROVED approval request"):
        db.execute(
            text(
                "UPDATE refund_transactions SET state = 'SUBMITTED', attempt_count = 2 "
                "WHERE id = :id"
            ),
            {"id": txn.id},
        )


def test_a_transaction_must_use_the_requests_payment(db: Session) -> None:
    request, payment = make_open_refund(db)
    approval = approve(db, request, "400.00")
    second = PaymentRecord(
        order_id=request.order_id,
        payment_reference="PAY-TEST-SECOND",
        method=payment.method,
        status="CAPTURED",
        amount=payment.amount,
        captured_at=NOW,
    )
    db.add(second)
    db.flush()
    with rejected(db, "foreign key"):
        db.add(transaction(request, second, approval, "400.00"))


def test_the_original_amount_snapshot_must_match_the_payment(db: Session) -> None:
    request, _ = make_open_refund(db)
    with rejected(db, "original transaction amount"):
        request.original_transaction_amount += Decimal("1000.00")


# --- concurrency and name resolution ---------------------------------------------------------


def test_guards_refuse_repeatable_read(empty_database_url: str) -> None:
    """Under REPEATABLE READ a guard cannot see a concurrently committed refund."""
    command.upgrade(alembic_config(empty_database_url), "head")
    engine = make_engine(empty_database_url)
    try:
        with make_session_factory(engine)() as session:
            session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            with rejected(session, "REPEATABLE READ"):
                session.execute(
                    text(
                        "SELECT opsledger_refuse_repeatable_read()",
                    )
                )
        definitions = engine.connect()
        with definitions as conn:
            for name in ("opsledger_guard_refund_transaction", "opsledger_guard_authorised_amount"):
                body = conn.execute(
                    text("SELECT prosrc FROM pg_proc WHERE proname = :n"), {"n": name}
                ).scalar_one()
                assert "opsledger_refuse_repeatable_read" in body, name
    finally:
        engine.dispose()


def test_guard_functions_pin_their_search_path(db: Session) -> None:
    unpinned = db.scalars(
        text(
            "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND proname LIKE 'opsledger%' AND NOT EXISTS ("
            "SELECT 1 FROM unnest(coalesce(p.proconfig, '{}')) c WHERE c LIKE 'search_path=%')"
        )
    ).all()
    assert unpinned == []


def test_a_temporary_table_cannot_hide_committed_refunds_from_the_guard(db: Session) -> None:
    """pg_temp is searched first for unqualified names unless the function pins its path."""
    request, payment, approval, _ = paid_refund(db)
    db.execute(text("CREATE TEMP TABLE refund_transactions (LIKE public.refund_transactions) "))
    second = transaction(request, payment, approval, "400.00")
    with rejected(db, "would exceed"):
        db.execute(
            text(
                "INSERT INTO public.refund_transactions (id, refund_request_id, "
                "approval_request_id, order_id, payment_record_id, idempotency_key, "
                "provider_reference, amount, state, reconciliation_status, attempt_count, "
                "completed_at) VALUES (gen_random_uuid(), :request, :approval, :order, :payment, "
                ":key, :reference, 400, 'SUCCEEDED', 'MATCHED', 1, now())"
            ),
            {
                "request": second.refund_request_id,
                "approval": second.approval_request_id,
                "order": second.order_id,
                "payment": second.payment_record_id,
                "key": second.idempotency_key,
                "reference": second.provider_reference,
            },
        )


# --- ledger and line items -------------------------------------------------------------------


def ledger_pair(
    txn: RefundTransaction, workspace_id: object, amount: str, *, order_id: object | None = None
) -> list[FinancialLedgerEntry]:
    journal = stable_id("test-journal", str(txn.id), amount, str(order_id))
    return [
        FinancialLedgerEntry(
            workspace_id=workspace_id,
            journal_id=journal,
            order_id=order_id or txn.order_id,
            refund_transaction_id=txn.id,
            entry_type="REFUND_EXECUTED",
            account_code=account,
            direction=direction,
            amount=Decimal(amount),
            occurred_at=NOW,
            description="test",
        )
        for account, direction in (("REFUNDS_PAID", "DEBIT"), ("PROVIDER_CLEARING", "CREDIT"))
    ]


def test_a_ledger_entry_must_belong_to_its_transactions_order(db: Session) -> None:
    request, _, _, txn = paid_refund(db)
    other = order(db, "ORD-1030")
    with rejected(db, "foreign key"):
        db.add_all(ledger_pair(txn, request.workspace_id, "400.00", order_id=other.id))


def test_a_refund_cannot_be_posted_to_the_ledger_twice(db: Session) -> None:
    request, _, _, txn = paid_refund(db)
    db.add_all(ledger_pair(txn, request.workspace_id, "400.00"))
    db.flush()
    again = ledger_pair(txn, request.workspace_id, "400.00")
    for entry in again:
        entry.journal_id = stable_id("test-journal", "again")
    with rejected(db, "duplicate key"):
        db.add_all(again)


@pytest.mark.parametrize(("state", "amount"), [("FAILED", "400.00"), ("SUCCEEDED", "401.00")])
def test_only_money_that_moved_is_posted(db: Session, state: str, amount: str) -> None:
    request, _, _, txn = paid_refund(db, state=state)
    with rejected(db, "ledger entry must match a SUCCEEDED refund"):
        db.add_all(ledger_pair(txn, request.workspace_id, amount))


@pytest.mark.parametrize("problem", ["quantity", "amount"])
def test_a_refund_item_is_bounded_by_its_order_line(db: Session, problem: str) -> None:
    request, _ = make_open_refund(db)
    line = db.execute(
        text("SELECT id, quantity, line_total FROM order_items WHERE order_id = :o LIMIT 1"),
        {"o": request.order_id},
    ).one()
    quantity = line.quantity + 1 if problem == "quantity" else 1
    amount = line.line_total + 1 if problem == "amount" else Decimal("1.00")
    with rejected(db, "exceeds the order line"):
        db.add(
            RefundItem(
                refund_request_id=request.id,
                order_id=request.order_id,
                order_item_id=line.id,
                quantity_requested=quantity,
                requested_amount=amount,
            )
        )


def test_seeded_records_satisfy_the_new_rules(db: Session) -> None:
    assert scalar(db, "SELECT count(*) FROM refund_transactions WHERE state = 'SUCCEEDED'") == 25
    assert db.scalars(select(RefundItem.id)).first() is not None
