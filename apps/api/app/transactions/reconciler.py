"""Find out what happened to refunds whose outcome is unknown, or which a crash left behind.

The provider is asked by idempotency key first. If it has no record, the same request is
sent again with the same key, within the same limit of three attempts. After that a person
takes over, and the refund is still not reported as failed.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import utcnow
from app.db.models import RefundRequest, RefundTransaction
from app.db.session import session_scope
from app.domain.enums import ReconciliationStatus, RefundTransactionState, TransactionEventType
from app.providers.simulator import PaymentSimulator, ProviderUnavailable
from app.transactions.executor import (
    MAX_ATTEMPTS,
    _cancel_shipments,
    _escalate,
    _event,
    _finalize,
    _locked,
    _send,
    _Work,
    transaction_result,
)

TS = RefundTransactionState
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
    with factory() as session:
        return [_Work(*row) for row in session.execute(stmt).all()]


def reconcile(
    factory: sessionmaker[Session],
    *,
    workspace_id: uuid.UUID | None = None,
    older_than: timedelta = timedelta(0),
    provider: PaymentSimulator | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Settle unsettled transactions. Returns how many are now settled or escalated."""
    provider = provider or PaymentSimulator(factory)
    settled = 0
    for work in pending(factory, workspace_id=workspace_id, older_than=older_than):
        with session_scope(factory) as session:
            txn = _locked(session, work)
            _event(session, txn, TransactionEventType.RECONCILE_QUERY, txn.state)
            attempts, quote_id = txn.attempt_count, txn.refund_request_id
        reference = provider.find(work.key)
        if reference:
            _finalize(factory, work, reference)
        elif attempts < MAX_ATTEMPTS:
            try:
                _cancel_shipments(factory, provider, work)
            except ProviderUnavailable:
                continue  # still pending; try again later
            _send(factory, provider, work, faults=None, sleep=sleep)
        else:
            _escalate(
                factory, work, "the outcome is still unknown after reconciliation",
                confirmed_failed=False,
            )  # fmt: skip
        if transaction_result(factory, quote_id).status.value != "PENDING_RECONCILIATION":
            settled += 1
    return settled
