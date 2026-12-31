"""Find out what happened to refunds whose outcome is unknown, or which a crash left behind.

The provider is asked by idempotency key first. If it has no record, the same request is
sent again with the same key, within the same limit of three attempts. After that a person
takes over, and the refund is still not reported as failed.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import utcnow
from app.db.models import (
    ApprovalRequest,
    RefundRequest,
    RefundTransaction,
    TransactionEvent,
)
from app.db.session import session_scope
from app.domain.enums import (
    ApprovalStatus,
    ReconciliationStatus,
    RefundTransactionState,
    TransactionEventType,
)
from app.providers.simulator import PaymentSimulator, ProviderUnavailable
from app.tools.contracts import ExecutionStatus
from app.transactions.approval import capability_for
from app.transactions.executor import (
    MAX_ATTEMPTS,
    _cancel_shipments,
    _escalate,
    _event,
    _finalize,
    _locked,
    _send,
    _Work,
    redeem,
    transaction_result,
)

log = logging.getLogger("opsledger")
TS = RefundTransactionState
# Separate from the three send attempts: how often one unsettled refund is taken up again.
MAX_RECOVERY_ATTEMPTS = 3
UNSETTLED = (TS.CREATED.value, TS.SUBMITTED.value, TS.UNKNOWN.value)


def pending(
    factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID | None = None,
    older_than: timedelta = timedelta(0),
) -> list[_Work]:
    stmt = (
        select(RefundTransaction.id, RefundRequest.workspace_id, RefundTransaction.idempotency_key)
        .join(RefundRequest, RefundRequest.id == RefundTransaction.refund_request_id)
        .where(
            RefundTransaction.state.in_(UNSETTLED),
            RefundTransaction.reconciliation_status != ReconciliationStatus.MANUAL_REVIEW.value,
            RefundTransaction.updated_at <= utcnow() - older_than,
        )
    )
    if workspace_id is not None:
        stmt = stmt.where(RefundRequest.workspace_id == workspace_id)
    stmt = stmt.order_by(RefundTransaction.updated_at)
    with factory() as session:
        return [_Work(*row) for row in session.execute(stmt).all()]


def unclaimed(
    factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID | None = None,
    older_than: timedelta = timedelta(0),
) -> list[str]:
    """Approvals a reviewer recorded that never reached execution (a crash or an error right
    after approving). Each gets a fresh capability; claiming it is still single-use."""
    stmt = select(ApprovalRequest).where(
        ApprovalRequest.status == ApprovalStatus.APPROVED.value,
        ApprovalRequest.decided_at <= utcnow() - older_than,
    )
    if workspace_id is not None:
        stmt = stmt.where(ApprovalRequest.workspace_id == workspace_id)
    with factory() as session:
        return [capability_for(a) for a in session.scalars(stmt)]


def reconcile(
    factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID | None = None,
    older_than: timedelta = timedelta(0),
    provider: PaymentSimulator | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Settle unsettled work. Returns how many are now settled or escalated. One that fails
    is logged and left for the next pass; it does not hold up the others."""
    provider = provider or PaymentSimulator(factory)
    settled = 0
    for token in unclaimed(factory, workspace_id=workspace_id, older_than=older_than):
        try:
            result = redeem(factory, token, provider=provider, sleep=sleep, replay_is_attack=False)
            settled += result.status != ExecutionStatus.PENDING_RECONCILIATION
        except Exception:
            log.exception("could not execute an approved refund")
    for work in pending(factory, workspace_id=workspace_id, older_than=older_than):
        try:
            settled += _settle(factory, provider, work, sleep)
        except Exception:
            log.exception("could not reconcile transaction %s", work.transaction_id)
    return settled


def _settle(
    factory: sessionmaker[Session],
    provider: PaymentSimulator,
    work: _Work,
    sleep: Callable[[float], None],
) -> bool:
    with session_scope(factory) as session:
        txn = _locked(session, work)
        _event(session, txn, TransactionEventType.RECONCILE_QUERY, txn.state)
        attempts, quote_id = txn.attempt_count, txn.refund_request_id
        session.flush()
        recoveries = session.scalar(
            select(func.count())
            .select_from(TransactionEvent)
            .where(
                TransactionEvent.refund_transaction_id == txn.id,
                TransactionEvent.event_type == TransactionEventType.RECONCILE_QUERY.value,
            )
        )
    reference = provider.find(work.key)
    if reference:
        _finalize(factory, work, reference)
    elif attempts < MAX_ATTEMPTS and (recoveries or 0) <= MAX_RECOVERY_ATTEMPTS:
        try:
            _cancel_shipments(factory, provider, work)
        except ProviderUnavailable:
            return False  # still pending; try again later
        _send(factory, provider, work, faults=None, sleep=sleep)
    else:
        _escalate(
            factory, work, "the outcome is still unknown after reconciliation",
            confirmed_failed=False,
        )  # fmt: skip
    status = transaction_result(factory, quote_id).status
    return status != ExecutionStatus.PENDING_RECONCILIATION
