"""A quote is a refund request awaiting approval. Its document is written once, to the
append-only approval history, and its hash is what a reviewer approves."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.models import (
    ApprovalEvent,
    ApprovalRequest,
    Order,
    OrderItem,
    RefundItem,
    RefundRequest,
)
from app.domain.enums import (
    ActorType,
    ApprovalEventType,
    ApprovalStatus,
    RefundMethod,
    RefundReason,
    RefundRequestStatus,
)
from app.rules.model import Quote
from app.tools.facts import captured_payment, order_requests

QUOTE_TTL = timedelta(hours=48)
ENGINE = "system:rules-engine"


def quote_hash(document: dict[str, Any]) -> str:
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def quote_document(
    order: Order, reason: RefundReason, method: RefundMethod, quote: Quote
) -> dict[str, Any]:
    return {
        "order_number": order.order_number,
        "reason": reason.value,
        "refund_method": method.value,
        "amount": str(quote.amount),
        "currency": "INR",
        "lines": [
            {
                "line_number": line.line_number,
                "name": line.name,
                "quantity": line.quantity,
                "amount": str(line.amount),
                "held_quantity": line.held_quantity,
            }
            for line in quote.lines
        ],
        "shipping_refund": str(quote.shipping_refund),
        "pickup_fee": str(quote.pickup_fee),
        "restocking_fee": str(quote.restocking_fee),
        "decision": quote.decision.value,
        "reasons": list(quote.reasons),
        "citations": list(quote.citations),
        "conditions": list(quote.conditions),
        "requires_cancellation": quote.requires_cancellation,
        "governing_date": quote.governing_date.isoformat(),
    }


def next_sequence(session: Session, approval_id: uuid.UUID) -> int:
    last = session.scalar(
        select(ApprovalEvent.sequence)
        .where(ApprovalEvent.approval_request_id == approval_id)
        .order_by(ApprovalEvent.sequence.desc())
        .limit(1)
    )
    return (last or 0) + 1


def add_approval_event(
    session: Session,
    approval: ApprovalRequest,
    event_type: ApprovalEventType,
    *,
    actor_type: ActorType,
    actor_id: str,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ApprovalEvent(
            approval_request_id=approval.id,
            sequence=next_sequence(session, approval.id),
            event_type=event_type.value,
            actor_type=actor_type.value,
            actor_id=actor_id,
            reason=reason,
            details=details or {},
            occurred_at=utcnow(),
        )
    )
    session.flush()


def stored_document(session: Session, approval: ApprovalRequest) -> dict[str, Any]:
    """The document the approval was requested for, checked against its hash and amount."""
    event = session.scalar(
        select(ApprovalEvent).where(
            ApprovalEvent.approval_request_id == approval.id,
            ApprovalEvent.event_type == ApprovalEventType.REQUESTED.value,
        )
    )
    document = dict(event.details.get("quote", {})) if event else {}
    if quote_hash(document) != approval.quote_hash or document.get("amount") != str(
        approval.amount
    ):
        raise ValueError("quote does not match what was submitted for approval")
    return document


def open_quotes(session: Session, order: Order) -> list[tuple[RefundRequest, ApprovalRequest]]:
    rows = session.execute(
        select(RefundRequest, ApprovalRequest)
        .join(ApprovalRequest, ApprovalRequest.refund_request_id == RefundRequest.id)
        .where(
            RefundRequest.order_id == order.id,
            RefundRequest.status == RefundRequestStatus.AWAITING_APPROVAL.value,
            ApprovalRequest.status == ApprovalStatus.PENDING.value,
        )
    ).all()
    return [(request, approval) for request, approval in rows]


def void_quote(
    session: Session, request: RefundRequest, approval: ApprovalRequest, reason: str
) -> None:
    approval.status = ApprovalStatus.VOIDED.value
    request.status = RefundRequestStatus.CANCELLED.value
    add_approval_event(
        session, approval, ApprovalEventType.VOIDED,
        actor_type=ActorType.SYSTEM, actor_id=ENGINE, reason=reason,
    )  # fmt: skip


def create_quote(
    session: Session,
    order: Order,
    document: dict[str, Any],
    quote: Quote,
    *,
    case_id: uuid.UUID | None,
) -> tuple[RefundRequest, ApprovalRequest]:
    payment = captured_payment(session, order)
    if payment is None:
        raise ValueError("a quote needs a captured payment")
    number = (
        f"RFD-{order.order_number.removeprefix('ORD-')}-{len(order_requests(session, order)) + 1}"
    )
    now = utcnow()
    request = RefundRequest(
        workspace_id=order.workspace_id,
        request_number=number,
        order_id=order.id,
        payment_record_id=payment.id,
        complaint_case_id=case_id,
        reason=document["reason"],
        status=RefundRequestStatus.AWAITING_APPROVAL.value,
        refund_method=document["refund_method"],
        original_transaction_amount=payment.amount,
        requested_amount=quote.amount,
        eligible_amount=quote.amount,
        eligibility_assessed_at=now,
        eligibility_clause_ids=list(quote.citations),
        requested_at=now,
    )
    session.add(request)
    session.flush()
    items = {
        item.line_number: item
        for item in session.scalars(select(OrderItem).where(OrderItem.order_id == order.id))
    }
    for line in quote.lines:
        session.add(
            RefundItem(
                refund_request_id=request.id,
                order_id=order.id,
                order_item_id=items[line.line_number].id,
                quantity_requested=line.quantity,
                requested_amount=line.amount,
                eligible_amount=line.amount,
            )
        )
    approval = ApprovalRequest(
        workspace_id=order.workspace_id,
        refund_request_id=request.id,
        status=ApprovalStatus.PENDING.value,
        amount=quote.amount,
        quote_hash=quote_hash(document),
        requested_by=ENGINE,
        requested_at=now,
        expires_at=now + QUOTE_TTL,
    )
    session.add(approval)
    session.flush()
    add_approval_event(
        session, approval, ApprovalEventType.REQUESTED,
        actor_type=ActorType.SYSTEM, actor_id=ENGINE, details={"quote": document},
    )  # fmt: skip
    return request, approval
