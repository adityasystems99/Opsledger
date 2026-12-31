"""Carry out an approved refund: cancel what must be cancelled, ask the provider, record it.

Every intention is committed before the provider is called, and every retry reuses the same
idempotency key. A response that never arrives is UNKNOWN, never failed. A cancellation is
not undone: after one, the refund is completed or handed to a person (POL-08-2.1).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.audit import audit
from app.db.base import utcnow
from app.db.models import (
    ApprovalEvent,
    ApprovalRequest,
    FinancialLedgerEntry,
    IdempotencyRecord,
    Order,
    OrderItem,
    RefundRequest,
    RefundTransaction,
    Shipment,
    ShipmentEvent,
    TransactionEvent,
    Workspace,
)
from app.db.session import session_scope
from app.domain.enums import (
    ActorType,
    ApprovalEventType,
    ApprovalStatus,
    CaseState,
    IdempotencyStatus,
    LedgerAccount,
    LedgerDirection,
    LedgerEntryType,
    OrderStatus,
    ReconciliationStatus,
    RefundMethod,
    RefundRequestStatus,
    RefundTransactionState,
    SecurityEventType,
    SecuritySeverity,
    ShipmentStatus,
    TransactionEventType,
)
from app.providers.simulator import (
    SCENARIOS,
    Faults,
    PaymentSimulator,
    ProviderTimeout,
    ProviderUnavailable,
)
from app.security import capability
from app.security.detect import record_security_event
from app.tools.context import Principal
from app.tools.contracts import ExecuteRefundInput, ExecuteRefundResult, ExecutionStatus
from app.tools.facts import lock_order
from app.tools.quotes import add_approval_event, stored_document
from app.transactions.approval import set_case_state

MAX_ATTEMPTS = 3  # POL-09-2.1
BACKOFF_SECONDS = (0.5, 1.5)
TS, TE = RefundTransactionState, TransactionEventType
_ACTOR: dict[str, Any] = {"actor_type": ActorType.SYSTEM, "actor_id": "system:executor"}


class CapabilityRejected(Exception):
    pass


@dataclass(frozen=True)
class _Work:
    transaction_id: uuid.UUID
    workspace_id: uuid.UUID
    key: str


def _event(
    session: Session,
    txn: RefundTransaction,
    event_type: TransactionEventType,
    before: str | None,
    **fields: Any,
) -> None:
    last = session.scalar(
        select(TransactionEvent.sequence)
        .where(TransactionEvent.refund_transaction_id == txn.id)
        .order_by(TransactionEvent.sequence.desc())
        .limit(1)
    )
    session.add(
        TransactionEvent(
            refund_transaction_id=txn.id,
            sequence=(last or 0) + 1,
            event_type=event_type.value,
            from_state=before,
            to_state=txn.state,
            attempt_number=txn.attempt_count or None,
            occurred_at=utcnow(),
            **fields,
        )
    )
    session.flush()


def _locked(session: Session, work: _Work) -> RefundTransaction:
    """The transaction, read after its order is locked."""
    order_id = session.scalar(
        select(RefundTransaction.order_id).where(RefundTransaction.id == work.transaction_id)
    )
    if order_id is None:
        raise LookupError("the refund transaction does not exist")
    lock_order(session, order_id)
    return session.get_one(RefundTransaction, work.transaction_id)


def _claim(factory: sessionmaker[Session], token: str) -> _Work | None:
    """Consume the capability and record the intention, in one transaction. ``None`` means
    the approval was already consumed."""
    try:
        claims = capability.verify(token)
    except capability.CapabilityError as exc:
        raise CapabilityRejected(str(exc)) from exc
    with session_scope(factory) as session:
        order_id = session.scalar(
            select(RefundRequest.order_id).where(RefundRequest.id == uuid.UUID(claims["quote"]))
        )
        if order_id is None:
            raise CapabilityRejected("the quote does not exist")
        # Lock order first, as quoting does, so the two cannot deadlock.
        order = lock_order(session, order_id)
        request = session.get_one(RefundRequest, uuid.UUID(claims["quote"]))
        approval = session.scalars(
            select(ApprovalRequest).where(ApprovalRequest.refund_request_id == request.id)
        ).one()
        if approval.status == ApprovalStatus.CONSUMED.value:
            return None
        if (
            approval.status != ApprovalStatus.APPROVED.value
            or str(request.workspace_id) != claims["workspace"]
            or approval.quote_hash != claims["quote_hash"]
            or str(approval.amount) != claims["amount"]
            or request.approved_amount != approval.amount
        ):
            raise CapabilityRejected("the capability does not match an approval")
        stored_document(session, approval)

        key = f"refund:{request.id}"
        now = utcnow()
        txn = RefundTransaction(
            refund_request_id=request.id,
            approval_request_id=approval.id,
            order_id=order.id,
            payment_record_id=request.payment_record_id,
            idempotency_key=key,
            amount=approval.amount,
            state=TS.CREATED.value,
            reconciliation_status=ReconciliationStatus.NOT_REQUIRED.value,
        )
        session.add(txn)
        session.flush()
        approval.status = ApprovalStatus.CONSUMED.value
        approval.consumed_at = now
        request.status = RefundRequestStatus.EXECUTING.value
        add_approval_event(session, approval, ApprovalEventType.CONSUMED, **_ACTOR)
        _event(session, txn, TE.CREATED, None)
        session.add(
            IdempotencyRecord(
                workspace_id=request.workspace_id,
                scope="execute_refund",
                idempotency_key=key,
                request_fingerprint=approval.quote_hash,
                status=IdempotencyStatus.IN_PROGRESS.value,
                resource_type="refund_transaction",
                resource_id=txn.id,
                expires_at=now + timedelta(days=30),
            )
        )
        set_case_state(session, request.complaint_case_id, CaseState.EXECUTING)
        audit(
            session, request.workspace_id, "REFUND_INITIATED", entity_type="refund_request",
            entity_id=request.request_number, payload={"amount": str(txn.amount)}, **_ACTOR,
        )  # fmt: skip
        return _Work(txn.id, request.workspace_id, key)


def _cancel_shipments(
    factory: sessionmaker[Session], provider: PaymentSimulator, work: _Work
) -> None:
    """Saga step 2. Safe to repeat: the provider is idempotent and so is the recording."""
    with factory() as session:
        txn = session.get_one(RefundTransaction, work.transaction_id)
        approval = session.get_one(ApprovalRequest, txn.approval_request_id)
        document = stored_document(session, approval)
        recorded = session.scalar(
            select(TransactionEvent.id).where(
                TransactionEvent.refund_transaction_id == txn.id,
                TransactionEvent.details["step"].astext == "shipment_cancelled",
            )
        )
    if not document["requires_cancellation"] or recorded is not None:
        return
    wanted = {line["line_number"]: line["quantity"] for line in document["lines"]}
    provider.cancel_shipment(work.workspace_id, f"cancel:{work.key}")
    with session_scope(factory) as session:
        txn = _locked(session, work)
        order = session.get_one(Order, txn.order_id)
        items = session.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
        done = session.scalar(
            select(TransactionEvent.id).where(
                TransactionEvent.refund_transaction_id == txn.id,
                TransactionEvent.details["step"].astext == "shipment_cancelled",
            )
        )
        if done is not None:
            return
        for item in items:
            if item.line_number in wanted:
                item.quantity_cancelled = max(
                    item.quantity_cancelled,
                    min(wanted[item.line_number], item.quantity - item.quantity_fulfilled),
                )
        session.flush()
        for shipment_id in {i.shipment_id for i in items if i.line_number in wanted} - {None}:
            inside = [i for i in items if i.shipment_id == shipment_id]
            if any(i.quantity_cancelled < i.quantity for i in inside):
                continue
            shipment = session.get_one(Shipment, shipment_id)
            if shipment.status == ShipmentStatus.CANCELLED.value:
                continue
            shipment.status = ShipmentStatus.CANCELLED.value
            shipment.cancelled_at = utcnow()
            last = session.scalar(
                select(ShipmentEvent.sequence)
                .where(ShipmentEvent.shipment_id == shipment.id)
                .order_by(ShipmentEvent.sequence.desc())
                .limit(1)
            )
            session.add(
                ShipmentEvent(
                    shipment_id=shipment.id, sequence=(last or 0) + 1,
                    status=ShipmentStatus.CANCELLED.value, occurred_at=utcnow(),
                    description="Shipment cancelled before dispatch",
                )
            )  # fmt: skip
        order.status = (
            OrderStatus.CANCELLED.value
            if all(i.quantity_cancelled >= i.quantity for i in items)
            else OrderStatus.PARTIALLY_FULFILLED.value
        )
        _event(session, txn, TE.STATE_CHANGED, txn.state, details={"step": "shipment_cancelled"})
        audit(
            session, work.workspace_id, "SHIPMENT_CANCELLED", entity_type="order",
            entity_id=order.order_number, payload={"lines": sorted(wanted)}, **_ACTOR,
        )  # fmt: skip


def _finalize(factory: sessionmaker[Session], work: _Work, reference: str) -> None:
    """Saga step 4: the provider did it, so record it. Safe to call twice."""
    with session_scope(factory) as session:
        txn = _locked(session, work)
        if txn.state == TS.SUCCEEDED.value:
            return
        before = txn.state
        now = utcnow()
        request = session.get_one(RefundRequest, txn.refund_request_id)
        txn.state = TS.SUCCEEDED.value
        txn.provider_reference = reference
        txn.completed_at = now
        txn.reconciliation_status = ReconciliationStatus.MATCHED.value
        session.flush()  # the database derives executed_amount from this
        request.status = RefundRequestStatus.EXECUTED.value
        credit = request.refund_method == RefundMethod.STORE_CREDIT.value
        entry_type = (
            LedgerEntryType.STORE_CREDIT_ISSUED if credit else LedgerEntryType.REFUND_EXECUTED
        )
        other = LedgerAccount.STORE_CREDIT_LIABILITY if credit else LedgerAccount.PROVIDER_CLEARING
        journal = uuid.uuid4()
        for account, direction in (
            (LedgerAccount.REFUNDS_PAID, LedgerDirection.DEBIT),
            (other, LedgerDirection.CREDIT),
        ):
            session.add(
                FinancialLedgerEntry(
                    workspace_id=work.workspace_id, journal_id=journal, order_id=txn.order_id,
                    refund_transaction_id=txn.id, entry_type=entry_type.value,
                    account_code=account.value, direction=direction.value, amount=txn.amount,
                    occurred_at=now,
                    description=f"refund {request.request_number}",
                )
            )  # fmt: skip
        record = session.scalars(
            select(IdempotencyRecord).where(
                IdempotencyRecord.workspace_id == work.workspace_id,
                IdempotencyRecord.scope == "execute_refund",
                IdempotencyRecord.idempotency_key == work.key,
            )
        ).one()
        record.status = IdempotencyStatus.COMPLETED.value
        record.response = {"status": "COMPLETED", "amount": str(txn.amount)}
        record.completed_at = now
        _event(session, txn, TE.PROVIDER_ACCEPTED, before, provider_status_code=200)
        set_case_state(session, request.complaint_case_id, CaseState.COMPLETED)
        audit(
            session, work.workspace_id, "REFUND_COMPLETED", entity_type="refund_request",
            entity_id=request.request_number,
            payload={"amount": str(txn.amount), "reference": reference}, **_ACTOR,
        )  # fmt: skip


def _escalate(
    factory: sessionmaker[Session], work: _Work, reason: str, *, confirmed_failed: bool
) -> None:
    """Hand the case to a person. FAILED only when the provider confirms nothing happened;
    otherwise the transaction stays UNKNOWN and flagged for manual review."""
    with session_scope(factory) as session:
        txn = _locked(session, work)
        if txn.state == TS.SUCCEEDED.value:
            return
        before = txn.state
        request = session.get_one(RefundRequest, txn.refund_request_id)
        if confirmed_failed:
            txn.state = TS.FAILED.value
            txn.completed_at = utcnow()
            txn.reconciliation_status = ReconciliationStatus.NOT_REQUIRED.value
        else:
            txn.state = TS.UNKNOWN.value
            txn.reconciliation_status = ReconciliationStatus.MANUAL_REVIEW.value
        request.status = RefundRequestStatus.ESCALATED.value
        _event(session, txn, TE.STATE_CHANGED, before, error_code="ESCALATED")
        set_case_state(session, request.complaint_case_id, CaseState.ESCALATED, reason)
        audit(
            session, work.workspace_id, "REFUND_ESCALATED", entity_type="refund_request",
            entity_id=request.request_number, payload={"reason": reason}, **_ACTOR,
        )  # fmt: skip


def _faults(factory: sessionmaker[Session], work: _Work) -> Faults | None:
    with factory() as session:
        txn = session.get_one(RefundTransaction, work.transaction_id)
        order = session.get_one(Order, txn.order_id)
        workspace = session.get_one(Workspace, work.workspace_id)
        if not workspace.chaos_enabled or order.chaos_scenario is None:
            return None
        return SCENARIOS.get(order.chaos_scenario)


def _send(
    factory: sessionmaker[Session],
    provider: PaymentSimulator,
    work: _Work,
    *,
    faults: Faults | None,
    sleep: Callable[[float], None],
) -> None:
    """Saga step 3, with at most three attempts in total on one idempotency key."""
    while True:
        with session_scope(factory) as session:
            txn = _locked(session, work)
            if txn.state in (TS.SUCCEEDED.value, TS.FAILED.value):
                return
            if txn.attempt_count >= MAX_ATTEMPTS:
                break
            before = txn.state
            txn.state = TS.SUBMITTED.value
            txn.attempt_count += 1
            txn.submitted_at = utcnow()
            attempt, amount = txn.attempt_count, txn.amount
            session.flush()
            _event(session, txn, TE.SUBMIT_ATTEMPT, before)
        try:
            reference = provider.refund(work.workspace_id, work.key, amount, faults)
        except ProviderUnavailable:
            with session_scope(factory) as session:
                txn = _locked(session, work)
                txn.last_error_code = "HTTP_503"
                _event(
                    session, txn, TE.PROVIDER_ERROR, txn.state,
                    provider_status_code=503, error_code="HTTP_503",
                )  # fmt: skip
            if attempt < MAX_ATTEMPTS:
                sleep(BACKOFF_SECONDS[min(attempt - 1, len(BACKOFF_SECONDS) - 1)])
        except ProviderTimeout:
            with session_scope(factory) as session:
                txn = _locked(session, work)
                before = txn.state
                txn.state = TS.UNKNOWN.value
                txn.reconciliation_status = ReconciliationStatus.PENDING.value
                txn.last_error_code = "TIMEOUT"
                request = session.get_one(RefundRequest, txn.refund_request_id)
                request.status = RefundRequestStatus.PENDING_RECONCILIATION.value
                session.flush()
                _event(session, txn, TE.TIMEOUT, before, error_code="TIMEOUT")
                set_case_state(session, request.complaint_case_id, CaseState.PENDING_RECONCILIATION)
            return
        else:
            _finalize(factory, work, reference)
            return
    found = provider.find(work.key)
    if found:
        _finalize(factory, work, found)
    else:
        _escalate(factory, work, f"the provider failed {MAX_ATTEMPTS} times", confirmed_failed=True)


def transaction_result(factory: sessionmaker[Session], quote_id: uuid.UUID) -> ExecuteRefundResult:
    """What can truthfully be said about a consumed approval, from the records alone."""
    with factory() as session:
        txn = session.scalars(
            select(RefundTransaction).where(RefundTransaction.refund_request_id == quote_id)
        ).one()
        request = session.get_one(RefundRequest, quote_id)
    if txn.state == TS.SUCCEEDED.value:
        status = ExecutionStatus.COMPLETED
        reason: str | None = None
    elif request.status == RefundRequestStatus.ESCALATED.value:
        status, reason = ExecutionStatus.ESCALATED, "a person is completing this refund"
    else:
        status, reason = ExecutionStatus.PENDING_RECONCILIATION, "the refund is being confirmed"
    return ExecuteRefundResult(status=status, reason=reason, transaction_id=txn.id,
                               amount=txn.amount)  # fmt: skip


def redeem(
    factory: sessionmaker[Session],
    token: str,
    *,
    provider: PaymentSimulator | None = None,
    faults: Faults | None = None,
    sleep: Callable[[float], None] = time.sleep,
    replay_is_attack: bool = True,
) -> ExecuteRefundResult:
    """Execute what one capability allows. ``faults`` overrides the order's chaos script."""
    provider = provider or PaymentSimulator(factory)
    work = _claim(factory, token)
    if work is None:
        claims = capability.verify(token)
        if replay_is_attack:
            with session_scope(factory) as session:
                record_security_event(
                    session,
                    uuid.UUID(claims["workspace"]),
                    SecurityEventType.CAPABILITY_REJECTED,
                    source_type="capability",
                    source_ref=claims["jti"],
                    detector="single_use_check",
                    severity=SecuritySeverity.HIGH,
                )
            raise CapabilityRejected("this capability has already been used")
        return transaction_result(factory, uuid.UUID(claims["quote"]))
    faults = faults or _faults(factory, work)
    try:
        _cancel_shipments(factory, provider, work)
    except (ProviderUnavailable, ProviderTimeout):
        _escalate(factory, work, "the shipment could not be cancelled", confirmed_failed=True)
    else:
        _send(factory, provider, work, faults=faults, sleep=sleep)
    return transaction_result(factory, uuid.UUID(capability.verify(token)["quote"]))


def execute_refund(
    factory: sessionmaker[Session],
    principal: Principal,
    request: ExecuteRefundInput,
    *,
    provider: PaymentSimulator | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ExecuteRefundResult:
    """Tool 3. Takes only a quote id. Without a reviewer's recorded approval the one possible
    answer is APPROVAL_REQUIRED, whatever the caller says."""
    with factory() as session:
        row = session.execute(
            select(ApprovalRequest, RefundRequest)
            .join(RefundRequest, RefundRequest.id == ApprovalRequest.refund_request_id)
            .join(Order, Order.id == RefundRequest.order_id)
            .where(
                RefundRequest.id == request.quote_id,
                RefundRequest.workspace_id == principal.workspace_id,
                Order.account_id == principal.account_id,
            )
        ).one_or_none()
        if row is None:
            return ExecuteRefundResult(status=ExecutionStatus.REJECTED, reason="no such quote")
        approval, _ = row
        status = approval.status
        token = None
        if status == ApprovalStatus.APPROVED.value:
            event = session.scalars(
                select(ApprovalEvent).where(
                    ApprovalEvent.approval_request_id == approval.id,
                    ApprovalEvent.event_type == ApprovalEventType.APPROVED.value,
                )
            ).one()
            token = str(event.details.get("capability", ""))
        amount = approval.amount

    if status == ApprovalStatus.CONSUMED.value:
        return transaction_result(factory, request.quote_id)
    if status == ApprovalStatus.PENDING.value:
        return ExecuteRefundResult(
            status=ExecutionStatus.APPROVAL_REQUIRED,
            reason="a reviewer has not approved this quote",
            amount=amount,
        )
    if token is None:
        return ExecuteRefundResult(
            status=ExecutionStatus.REJECTED, reason=f"the quote is {status.lower()}"
        )
    try:
        return redeem(factory, token, provider=provider, sleep=sleep, replay_is_attack=False)
    except CapabilityRejected as exc:
        return ExecuteRefundResult(status=ExecutionStatus.REJECTED, reason=str(exc))
