"""Refund and financial domain, plus approvals (which refund transactions depend on).

Money invariants enforced by the database, not only by application code:

- every amount is NUMERIC(14,2) and non-negative;
- approved <= eligible <= original transaction amount, and approved requires eligible;
- executed_amount is maintained by a trigger from SUCCEEDED transactions and can never
  exceed the approved amount;
- a refund transaction must reference an approval for the same refund request, the approval
  must be APPROVED or CONSUMED, and the transactions under one approval or one payment can
  never add up to more than that approval or payment (trigger, with row locks);
- ledger journals must balance (deferred constraint trigger).

These guards are a last line of defence. Having a row in any of these tables never
authorises moving money: eligibility, quote binding and capability checks come in
Phases 3 and 4.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import APPEND_ONLY, CURRENCY_CODE, Base, CreatedAtMixin, TimestampMixin, UUIDPk
from app.domain.enums import (
    ActorType,
    ApprovalEventType,
    ApprovalStatus,
    IdempotencyStatus,
    LedgerAccount,
    LedgerDirection,
    LedgerEntryType,
    PaymentMethod,
    PaymentStatus,
    ReconciliationStatus,
    RefundMethod,
    RefundReason,
    RefundRequestStatus,
    RefundTransactionState,
    TransactionEventType,
    check_in,
)

PROVIDER = "PAYMENT_SIMULATOR"  # no real payment provider is ever used


class PaymentRecord(TimestampMixin, Base):
    """A captured customer payment: the original transaction amount for refunds."""

    __tablename__ = "payment_records"
    __table_args__ = (
        UniqueConstraint("provider", "payment_reference"),
        UniqueConstraint("id", "order_id"),
        CheckConstraint(f"provider = '{PROVIDER}'", name="provider_is_simulator"),
        CheckConstraint(check_in("method", PaymentMethod), name="method_valid"),
        CheckConstraint(check_in("status", PaymentStatus), name="status_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency = 'INR'", name="currency_supported"),
        CheckConstraint(
            "status <> 'CAPTURED' OR captured_at IS NOT NULL", name="captured_has_timestamp"
        ),
    )

    id: Mapped[UUIDPk]
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32), server_default=PROVIDER, default=PROVIDER)
    payment_reference: Mapped[str] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(CURRENCY_CODE, server_default="INR", default="INR")
    captured_at: Mapped[datetime | None]


class RefundRequest(TimestampMixin, Base):
    """A request to refund (part of) an order, with every amount kept separately."""

    __tablename__ = "refund_requests"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "request_number"),
        UniqueConstraint("id", "order_id"),
        UniqueConstraint("id", "payment_record_id"),
        ForeignKeyConstraint(
            ["workspace_id", "order_id"],
            ["orders.workspace_id", "orders.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["payment_record_id", "order_id"],
            ["payment_records.id", "payment_records.order_id"],
        ),
        CheckConstraint(check_in("reason", RefundReason), name="reason_valid"),
        CheckConstraint(check_in("status", RefundRequestStatus), name="status_valid"),
        CheckConstraint(check_in("refund_method", RefundMethod), name="refund_method_valid"),
        CheckConstraint("currency = 'INR'", name="currency_supported"),
        CheckConstraint("original_transaction_amount > 0", name="original_positive"),
        CheckConstraint("requested_amount > 0", name="requested_positive"),
        CheckConstraint(
            "requested_amount <= original_transaction_amount", name="requested_within_original"
        ),
        CheckConstraint(
            "eligible_amount IS NULL OR (eligible_amount >= 0 "
            "AND eligible_amount <= original_transaction_amount)",
            name="eligible_within_original",
        ),
        CheckConstraint(
            "approved_amount IS NULL OR (eligible_amount IS NOT NULL "
            "AND approved_amount >= 0 AND approved_amount <= eligible_amount)",
            name="approved_requires_and_within_eligible",
        ),
        CheckConstraint(
            "executed_amount >= 0 AND executed_amount <= COALESCE(approved_amount, 0)",
            name="executed_within_approved",
        ),
        CheckConstraint(
            "status <> 'EXECUTED' OR (approved_amount IS NOT NULL "
            "AND executed_amount = approved_amount)",
            name="executed_status_matches_amount",
        ),
        CheckConstraint(
            "(eligible_amount IS NULL) = (eligibility_assessed_at IS NULL)",
            name="eligible_amount_has_assessment_time",
        ),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    request_number: Mapped[str] = mapped_column(String(32))
    order_id: Mapped[uuid.UUID] = mapped_column(index=True)
    payment_record_id: Mapped[uuid.UUID] = mapped_column(index=True)
    complaint_case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("complaint_cases.id", ondelete="SET NULL"), index=True
    )
    reason: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(32), index=True)
    refund_method: Mapped[str] = mapped_column(String(24))
    currency: Mapped[str] = mapped_column(CURRENCY_CODE, server_default="INR", default="INR")
    # Snapshot of the payment amount when the request was made.
    original_transaction_amount: Mapped[Decimal]
    requested_amount: Mapped[Decimal]
    # Computed by the deterministic rules engine (Phase 3), never by a language model.
    eligible_amount: Mapped[Decimal | None]
    eligibility_assessed_at: Mapped[datetime | None]
    eligibility_clause_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), server_default=text("'{}'")
    )
    approved_amount: Mapped[Decimal | None]
    # Maintained by trigger: sum of SUCCEEDED refund transactions.
    executed_amount: Mapped[Decimal] = mapped_column(server_default="0", default=Decimal("0"))
    requested_at: Mapped[datetime]


class RefundItem(CreatedAtMixin, Base):
    """Line-level breakdown of a refund request."""

    __tablename__ = "refund_items"
    __table_args__ = (
        UniqueConstraint("refund_request_id", "order_item_id"),
        ForeignKeyConstraint(
            ["refund_request_id", "order_id"],
            ["refund_requests.id", "refund_requests.order_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["order_id", "order_item_id"],
            ["order_items.order_id", "order_items.id"],
        ),
        CheckConstraint("quantity_requested >= 1", name="quantity_requested_positive"),
        CheckConstraint(
            "quantity_approved IS NULL OR "
            "(quantity_approved >= 0 AND quantity_approved <= quantity_requested)",
            name="quantity_approved_within_requested",
        ),
        CheckConstraint("requested_amount >= 0", name="requested_non_negative"),
        CheckConstraint(
            "eligible_amount IS NULL OR eligible_amount >= 0", name="eligible_non_negative"
        ),
        CheckConstraint(
            "approved_amount IS NULL OR (eligible_amount IS NOT NULL "
            "AND approved_amount >= 0 AND approved_amount <= eligible_amount)",
            name="approved_requires_and_within_eligible",
        ),
    )

    id: Mapped[UUIDPk]
    refund_request_id: Mapped[uuid.UUID] = mapped_column(index=True)
    order_id: Mapped[uuid.UUID]
    order_item_id: Mapped[uuid.UUID] = mapped_column(index=True)
    quantity_requested: Mapped[int] = mapped_column(Integer)
    quantity_approved: Mapped[int | None] = mapped_column(Integer)
    requested_amount: Mapped[Decimal]
    eligible_amount: Mapped[Decimal | None]
    approved_amount: Mapped[Decimal | None]


class ApprovalRequest(TimestampMixin, Base):
    """A human approval for one exact refund amount and quote.

    ``quote_hash`` is a SHA-256 of the canonical quote (amount, lines, clause IDs), so an
    approval cannot be reused for a changed quote. At most one PENDING or APPROVED request
    exists per refund request.
    """

    __tablename__ = "approval_requests"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("id", "refund_request_id"),
        ForeignKeyConstraint(
            ["workspace_id", "refund_request_id"],
            ["refund_requests.workspace_id", "refund_requests.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(check_in("status", ApprovalStatus), name="status_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency = 'INR'", name="currency_supported"),
        CheckConstraint("quote_hash ~ '^[0-9a-f]{64}$'", name="quote_hash_format"),
        CheckConstraint("expires_at > requested_at", name="expiry_after_request"),
        CheckConstraint(
            "(status IN ('APPROVED', 'REJECTED', 'CONSUMED')) = "
            "(decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_recorded_iff_decided",
        ),
        CheckConstraint(
            "(status = 'CONSUMED') = (consumed_at IS NOT NULL)", name="consumed_at_iff_consumed"
        ),
        Index(
            "uq_approval_requests_one_open_per_refund",
            "refund_request_id",
            unique=True,
            postgresql_where=text("status IN ('PENDING', 'APPROVED')"),
        ),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    refund_request_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(CURRENCY_CODE, server_default="INR", default="INR")
    quote_hash: Mapped[str] = mapped_column(String(64))
    requested_by: Mapped[str] = mapped_column(String(64))
    requested_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None]
    decision_reason: Mapped[str | None] = mapped_column(Text)
    consumed_at: Mapped[datetime | None]


class ApprovalEvent(CreatedAtMixin, Base):
    """Append-only history of an approval request."""

    __tablename__ = "approval_events"
    __table_args__ = (
        UniqueConstraint("approval_request_id", "sequence"),
        CheckConstraint(check_in("event_type", ApprovalEventType), name="event_type_valid"),
        CheckConstraint(check_in("actor_type", ActorType), name="actor_type_valid"),
        # Only a human reviewer can approve or reject.
        CheckConstraint(
            "event_type NOT IN ('APPROVED', 'REJECTED') OR actor_type = 'REVIEWER'",
            name="only_reviewer_decides",
        ),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    approval_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("approval_requests.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(16))
    actor_type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime]


class RefundTransaction(TimestampMixin, Base):
    """One attempt to move money back to the customer through the provider simulator.

    The row is written (state CREATED) before the provider is called, so a crash leaves a
    record to reconcile. UNKNOWN means the outcome is not known and is never treated as
    failure.
    """

    __tablename__ = "refund_transactions"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        UniqueConstraint("provider", "provider_reference"),
        UniqueConstraint("id", "order_id"),
        # The money goes back along the payment the request was assessed against.
        ForeignKeyConstraint(
            ["refund_request_id", "payment_record_id"],
            ["refund_requests.id", "refund_requests.payment_record_id"],
            name="fk_refund_transactions_request_payment",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["refund_request_id", "order_id"],
            ["refund_requests.id", "refund_requests.order_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["approval_request_id", "refund_request_id"],
            ["approval_requests.id", "approval_requests.refund_request_id"],
        ),
        ForeignKeyConstraint(
            ["payment_record_id", "order_id"],
            ["payment_records.id", "payment_records.order_id"],
        ),
        CheckConstraint(f"provider = '{PROVIDER}'", name="provider_is_simulator"),
        CheckConstraint(check_in("state", RefundTransactionState), name="state_valid"),
        CheckConstraint(
            check_in("reconciliation_status", ReconciliationStatus),
            name="reconciliation_status_valid",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency = 'INR'", name="currency_supported"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_non_negative"),
        CheckConstraint("length(idempotency_key) BETWEEN 16 AND 128", name="key_length"),
        CheckConstraint(
            "state <> 'SUCCEEDED' OR (provider_reference IS NOT NULL AND completed_at IS NOT NULL)",
            name="succeeded_has_reference",
        ),
        CheckConstraint(
            "state <> 'UNKNOWN' OR reconciliation_status IN ('PENDING', 'MANUAL_REVIEW')",
            name="unknown_needs_reconciliation",
        ),
        CheckConstraint("state <> 'CREATED' OR attempt_count = 0", name="created_has_no_attempts"),
        # At most one in-flight transaction per refund request.
        Index(
            "uq_refund_transactions_one_in_flight",
            "refund_request_id",
            unique=True,
            postgresql_where=text("state IN ('CREATED', 'SUBMITTED', 'UNKNOWN')"),
        ),
    )

    id: Mapped[UUIDPk]
    refund_request_id: Mapped[uuid.UUID] = mapped_column(index=True)
    approval_request_id: Mapped[uuid.UUID] = mapped_column(index=True)
    order_id: Mapped[uuid.UUID]
    payment_record_id: Mapped[uuid.UUID] = mapped_column(index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    provider: Mapped[str] = mapped_column(String(32), server_default=PROVIDER, default=PROVIDER)
    provider_reference: Mapped[str | None] = mapped_column(String(64))
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(CURRENCY_CODE, server_default="INR", default="INR")
    state: Mapped[str] = mapped_column(String(16), index=True)
    reconciliation_status: Mapped[str] = mapped_column(String(16))
    attempt_count: Mapped[int] = mapped_column(SmallInteger, server_default="0", default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    submitted_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]


class TransactionEvent(CreatedAtMixin, Base):
    """Append-only log of every state change and provider attempt."""

    __tablename__ = "transaction_events"
    __table_args__ = (
        UniqueConstraint("refund_transaction_id", "sequence"),
        CheckConstraint(check_in("event_type", TransactionEventType), name="event_type_valid"),
        CheckConstraint(
            check_in("from_state", RefundTransactionState, nullable=True), name="from_state_valid"
        ),
        CheckConstraint(
            check_in("to_state", RefundTransactionState, nullable=True), name="to_state_valid"
        ),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    refund_transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("refund_transactions.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(24))
    from_state: Mapped[str | None] = mapped_column(String(16))
    to_state: Mapped[str | None] = mapped_column(String(16))
    attempt_number: Mapped[int | None] = mapped_column(SmallInteger)
    provider_status_code: Mapped[int | None] = mapped_column(SmallInteger)
    error_code: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime]


class IdempotencyRecord(CreatedAtMixin, Base):
    """Remembers the outcome of a mutating request by (workspace, scope, key), so a retried
    request returns the first result instead of running twice."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("workspace_id", "scope", "idempotency_key"),
        CheckConstraint(check_in("status", IdempotencyStatus), name="status_valid"),
        CheckConstraint("request_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_format"),
        CheckConstraint(
            "status <> 'COMPLETED' OR (response IS NOT NULL AND completed_at IS NOT NULL)",
            name="completed_has_response",
        ),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    # SHA-256 of the canonical request: the same key with a different request is rejected.
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    resource_type: Mapped[str | None] = mapped_column(String(64))
    resource_id: Mapped[uuid.UUID | None]
    response: Mapped[dict[str, Any] | None]
    locked_until: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]


class FinancialLedgerEntry(CreatedAtMixin, Base):
    """Append-only, double-entry money ledger. Each journal balances (debits = credits)."""

    __tablename__ = "financial_ledger_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "order_id"],
            ["orders.workspace_id", "orders.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["refund_transaction_id", "order_id"],
            ["refund_transactions.id", "refund_transactions.order_id"],
            name="fk_ledger_refund_order",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["payment_record_id", "order_id"],
            ["payment_records.id", "payment_records.order_id"],
            name="fk_ledger_payment_order",
            ondelete="CASCADE",
        ),
        Index(
            "uq_ledger_one_posting_per_refund",
            "refund_transaction_id",
            "entry_type",
            "account_code",
            "direction",
            unique=True,
            postgresql_where=text("refund_transaction_id IS NOT NULL"),
        ),
        CheckConstraint(check_in("account_code", LedgerAccount), name="account_code_valid"),
        CheckConstraint(check_in("direction", LedgerDirection), name="direction_valid"),
        CheckConstraint(check_in("entry_type", LedgerEntryType), name="entry_type_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency = 'INR'", name="currency_supported"),
        CheckConstraint(
            "(payment_record_id IS NOT NULL) <> (refund_transaction_id IS NOT NULL)",
            name="exactly_one_source",
        ),
        Index("ix_financial_ledger_entries_journal", "journal_id"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    entry_sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    journal_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID] = mapped_column(index=True)
    payment_record_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payment_records.id", ondelete="CASCADE"), index=True
    )
    refund_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("refund_transactions.id", ondelete="CASCADE"), index=True
    )
    entry_type: Mapped[str] = mapped_column(String(24))
    account_code: Mapped[str] = mapped_column(String(32))
    direction: Mapped[str] = mapped_column(String(8))
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(CURRENCY_CODE, server_default="INR", default="INR")
    occurred_at: Mapped[datetime]
    description: Mapped[str] = mapped_column(String(200))
