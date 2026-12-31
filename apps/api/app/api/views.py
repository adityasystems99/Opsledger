"""Read models for the dashboard. Everything is scoped to the viewer's workspace, and a
customer only ever sees their own account."""

from __future__ import annotations

import math
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.pricing import PRICE_SOURCE, PRICES, PRICES_AS_OF, cost_usd
from app.api.auth import Viewer
from app.db.models import (
    AgentToolEvent,
    AgentTrace,
    ApprovalEvent,
    ApprovalRequest,
    AuditEvent,
    ClaimEvidence,
    ComplaintCase,
    ComplaintMessage,
    ConversationSession,
    Customer,
    CustomerAccount,
    DamageClaim,
    Order,
    OrderItem,
    PaymentRecord,
    ProductSnapshot,
    RefundRequest,
    RefundTransaction,
    SecurityEvent,
    TransactionEvent,
    Workspace,
)
from app.orders import TEST_ORDER_PREFIXES, clauses
from app.tools.quotes import stored_document
from app.transactions.integrity import verify


def _orders(session: Session, viewer: Viewer) -> list[dict[str, Any]]:
    stmt = (
        select(Order, Customer.full_name, CustomerAccount.tier_code)
        .join(CustomerAccount, CustomerAccount.id == Order.account_id)
        .join(Customer, Customer.id == CustomerAccount.customer_id)
        .where(Order.workspace_id == viewer.workspace_id)
        .order_by(Order.order_number)
    )
    if viewer.role == "CUSTOMER":
        stmt = stmt.where(Order.account_id == viewer.account_id)
    rows = session.execute(stmt).all()
    names: dict[uuid.UUID, list[str]] = {}
    for order_id, quantity, name in session.execute(
        select(OrderItem.order_id, OrderItem.quantity, ProductSnapshot.name)
        .join(ProductSnapshot, ProductSnapshot.id == OrderItem.product_snapshot_id)
        .where(OrderItem.order_id.in_([order.id for order, _, _ in rows]))
        .order_by(OrderItem.line_number)
    ):
        names.setdefault(order_id, []).append(f"{quantity} x {name}")
    ids = [order.id for order, _, _ in rows]
    payments = dict(
        session.execute(
            select(PaymentRecord.order_id, PaymentRecord.status).where(
                PaymentRecord.order_id.in_(ids)
            )
        )
        .tuples()
        .all()
    )
    latest_refund = dict(
        session.execute(
            select(RefundRequest.order_id, RefundRequest.status)
            .where(RefundRequest.order_id.in_(ids))
            .order_by(RefundRequest.requested_at)  # the newest one wins
        )
        .tuples()
        .all()
    )
    return [
        {
            "order_number": order.order_number,
            "customer": name,
            "tier": tier,
            "status": order.status,
            "placed_at": order.placed_at.isoformat(),
            "total": str(order.total_amount),
            "items": names.get(order.id, []),
            "chaos": order.chaos_scenario,
            "payment_status": payments.get(order.id, "NONE"),
            "refund_status": latest_refund.get(order.id, "NONE"),
            "test_order": order.order_number.startswith(TEST_ORDER_PREFIXES),
        }
        for order, name, tier in rows
    ]


def _refunds(session: Session, viewer: Viewer) -> list[dict[str, Any]]:
    stmt = (
        select(RefundRequest, Order.order_number, RefundTransaction)
        .join(Order, Order.id == RefundRequest.order_id)
        .outerjoin(RefundTransaction, RefundTransaction.refund_request_id == RefundRequest.id)
        .where(RefundRequest.workspace_id == viewer.workspace_id)
        .order_by(RefundRequest.requested_at.desc(), RefundRequest.request_number)
    )
    if viewer.role == "CUSTOMER":
        stmt = stmt.where(Order.account_id == viewer.account_id)
    return [
        {
            "quote_id": str(request.id),
            "number": request.request_number,
            "order_number": order_number,
            "reason": request.reason,
            "status": request.status,
            "amount": str(
                request.approved_amount
                if request.approved_amount is not None
                else request.eligible_amount or 0
            ),
            "executed": str(request.executed_amount),
            "transaction_state": txn.state if txn else None,
            "attempts": txn.attempt_count if txn else 0,
            "reconciliation": txn.reconciliation_status if txn else None,
            "provider_reference": txn.provider_reference if txn else None,
            "requested_at": request.requested_at.isoformat(),
        }
        for request, order_number, txn in session.execute(stmt).all()
    ]


def _approvals(session: Session, viewer: Viewer) -> list[dict[str, Any]]:
    rows = session.execute(
        select(RefundRequest, ApprovalRequest)
        .join(ApprovalRequest, ApprovalRequest.refund_request_id == RefundRequest.id)
        .where(
            RefundRequest.workspace_id == viewer.workspace_id,
            ApprovalRequest.status == "PENDING",
        )
        .order_by(ApprovalRequest.requested_at.desc())
    ).all()
    result = []
    for request, approval in rows:
        document = stored_document(session, approval)
        flags = []
        if request.complaint_case_id:
            flags = list(
                session.scalars(
                    select(SecurityEvent.event_type).where(
                        SecurityEvent.complaint_case_id == request.complaint_case_id
                    )
                )
            )
        result.append(
            {
                "quote_id": str(request.id),
                "number": request.request_number,
                "amount": str(approval.amount),
                "expires_at": approval.expires_at.isoformat(),
                "quote": document,
                "clauses": clauses(session, document["citations"]),
                "security_flags": sorted(set(flags)),
            }
        )
    return result


def _claims(session: Session, viewer: Viewer) -> list[dict[str, Any]]:
    stmt = (
        select(DamageClaim, Order.order_number, ProductSnapshot.name)
        .join(Order, Order.id == DamageClaim.order_id)
        .join(OrderItem, OrderItem.id == DamageClaim.order_item_id)
        .join(ProductSnapshot, ProductSnapshot.id == OrderItem.product_snapshot_id)
        .where(Order.workspace_id == viewer.workspace_id, DamageClaim.status == "NEEDS_EVIDENCE")
    )
    if viewer.role == "CUSTOMER":
        stmt = stmt.where(Order.account_id == viewer.account_id)
    result = []
    for claim, order_number, name in session.execute(stmt).all():
        evidence = session.scalars(
            select(ClaimEvidence).where(ClaimEvidence.damage_claim_id == claim.id)
        ).all()
        result.append(
            {
                "claim_id": str(claim.id),
                "order_number": order_number,
                "item": name,
                "claimed_quantity": claim.claimed_quantity,
                "description": claim.description,  # untrusted: the UI shows it as text
                "evidence": [
                    {"type": e.evidence_type, "description": e.description} for e in evidence
                ],
            }
        )
    return result


def dashboard(session: Session, viewer: Viewer) -> dict[str, Any]:
    workspace = session.get_one(Workspace, viewer.workspace_id)
    reviewer = viewer.role == "REVIEWER"
    cases = select(ComplaintCase).where(ComplaintCase.workspace_id == viewer.workspace_id)
    if not reviewer:
        cases = cases.where(ComplaintCase.customer_account_id == viewer.account_id)
    data: dict[str, Any] = {
        "role": viewer.role,
        "senior": viewer.senior,
        "business_date": workspace.business_date.isoformat(),
        "chaos_enabled": workspace.chaos_enabled,
        "expires_at": workspace.expires_at.isoformat() if workspace.expires_at else None,
        "orders": _orders(session, viewer),
        "refunds": _refunds(session, viewer),
        "claims": _claims(session, viewer),
        "cases": [
            {
                "case_id": str(c.id),
                "number": c.case_number,
                "state": c.state,
                "priority": c.priority,
                "category": c.category,
                "escalation_reason": c.escalation_reason if reviewer else None,
                "opened_at": c.opened_at.isoformat(),
            }
            for c in session.scalars(cases.order_by(ComplaintCase.opened_at.desc()).limit(30))
        ],
    }
    if viewer.account_id:  # which demo customer the conversation belongs to
        data["customer"] = session.scalar(
            select(Customer.customer_ref)
            .join(CustomerAccount, CustomerAccount.customer_id == Customer.id)
            .where(CustomerAccount.id == viewer.account_id)
        )
    if reviewer:
        data["approvals"] = _approvals(session, viewer)
        data["security_events"] = [
            {
                "type": e.event_type,
                "severity": e.severity,
                "source": e.source_type,
                "detected_at": e.detected_at.isoformat(),
            }
            for e in session.scalars(
                select(SecurityEvent)
                .where(SecurityEvent.workspace_id == viewer.workspace_id)
                .order_by(SecurityEvent.detected_at.desc())
                .limit(30)
            )
        ]
        data["audit"] = [
            {
                "sequence": e.sequence,
                "type": e.event_type,
                "actor": e.actor_type,
                "entity": e.entity_id,
                "hash": (e.entry_hash or "")[:12],
                "at": e.occurred_at.isoformat(),
            }
            for e in session.scalars(
                select(AuditEvent)
                .where(AuditEvent.workspace_id == viewer.workspace_id)
                .order_by(AuditEvent.sequence.desc())
                .limit(40)
            )
        ]
        data["integrity"] = verify(session, viewer.workspace_id)
    return data


def trace(session: Session, viewer: Viewer, case_id: uuid.UUID) -> dict[str, Any] | None:
    case = session.get(ComplaintCase, case_id)
    if case is None or case.workspace_id != viewer.workspace_id:
        return None
    if viewer.role == "CUSTOMER" and case.customer_account_id != viewer.account_id:
        return None
    turns = []
    for t in session.scalars(
        select(AgentTrace)
        .where(AgentTrace.complaint_case_id == case.id)
        .order_by(AgentTrace.started_at)
    ):
        tools = session.scalars(
            select(AgentToolEvent)
            .where(AgentToolEvent.agent_trace_id == t.id)
            .order_by(AgentToolEvent.sequence)
        ).all()
        turns.append(
            {
                "turn": t.turn_number,
                "status": t.status,
                "model": t.model_id,
                "model_calls": t.model_call_count,
                "tokens": t.prompt_tokens + t.completion_tokens,
                "prompt_tokens": t.prompt_tokens,
                "completion_tokens": t.completion_tokens,
                "cost_usd": _money_string(
                    cost_usd(t.model_id, t.prompt_tokens, t.completion_tokens)
                ),
                "latency_ms": t.latency_ms,
                "steps": t.details.get("steps", []),
                "tools": [
                    {
                        "name": e.tool_name,
                        "status": e.status,
                        "latency_ms": e.latency_ms,
                        "arguments": e.arguments,
                        "result": e.result,
                    }
                    for e in tools
                ],
            }
        )
    money = session.execute(
        select(RefundRequest.request_number, TransactionEvent)
        .join(RefundTransaction, RefundTransaction.refund_request_id == RefundRequest.id)
        .join(TransactionEvent, TransactionEvent.refund_transaction_id == RefundTransaction.id)
        .where(RefundRequest.complaint_case_id == case.id)
        .order_by(TransactionEvent.occurred_at, TransactionEvent.sequence)
    ).all()
    decisions = session.execute(
        select(RefundRequest.request_number, ApprovalEvent)
        .join(ApprovalRequest, ApprovalRequest.refund_request_id == RefundRequest.id)
        .join(ApprovalEvent, ApprovalEvent.approval_request_id == ApprovalRequest.id)
        .where(RefundRequest.complaint_case_id == case.id)
        .order_by(ApprovalEvent.occurred_at, ApprovalEvent.sequence)
    ).all()
    return {
        "case_id": str(case.id),
        "number": case.case_number,
        "state": case.state,
        "approvals": [
            {
                "refund": number,
                "event": e.event_type,
                "actor": e.actor_id,
                "reason": e.reason,
                "at": e.occurred_at.isoformat(),
            }
            for number, e in decisions
        ],
        "messages": [
            {"author": m.author_role, "body": m.body, "at": m.sent_at.isoformat()}
            for m in session.scalars(
                select(ComplaintMessage)
                .where(ComplaintMessage.complaint_case_id == case.id)
                .order_by(ComplaintMessage.sequence)
            )
        ],
        "turns": turns,
        "money": [
            {
                "refund": number,
                "event": e.event_type,
                "from": e.from_state,
                "to": e.to_state,
                "attempt": e.attempt_number,
                "status_code": e.provider_status_code,
                "error": e.error_code,
                "at": e.occurred_at.isoformat(),
            }
            for number, e in money
        ],
    }


def _money_string(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.6f}"


def chat_reply(session: Session, said: dict[str, Any], case_state: str) -> dict[str, Any]:
    """A turn's answer as the browser shows it, with the quote's breakdown if there is one."""
    quote = None
    if said.get("quote_id"):
        approval = session.scalars(
            select(ApprovalRequest).where(
                ApprovalRequest.refund_request_id == uuid.UUID(said["quote_id"])
            )
        ).one()
        quote = stored_document(session, approval)
    return {
        "quote": quote,
        "reply": said["reply"],
        "case_id": said["case_id"],
        "case_state": case_state,
        "decision": said["decision"],
        "quote_id": said["quote_id"],
        "amount": said["amount"],
        "citations": said["citations"],
    }


def conversation(session: Session, viewer: Viewer) -> list[dict[str, Any]]:
    """The turns of this visitor's current conversation, oldest first. A turn that failed
    before it could be answered keeps the message and has no reply."""
    if viewer.session_id is None:
        return []
    traces = session.scalars(
        select(AgentTrace)
        .join(ConversationSession, ConversationSession.id == AgentTrace.conversation_session_id)
        .where(
            ConversationSession.id == viewer.session_id,
            ConversationSession.workspace_id == viewer.workspace_id,
        )
        .order_by(AgentTrace.turn_number)
    ).all()
    turns = []
    for t in traces:
        said = t.details.get("said")
        if not said:
            continue
        reply = None
        if "reply" in said:
            case = session.get_one(ComplaintCase, uuid.UUID(said["case_id"]))
            reply = chat_reply(session, said, case.state)
        turns.append({"message": said["message"], "at": t.started_at.isoformat(), "reply": reply})
    return turns


def _percentile(ordered: list[int], share: int) -> int | None:
    """Nearest rank: the smallest value with at least ``share`` percent at or below it."""
    return ordered[math.ceil(share * len(ordered) / 100) - 1] if ordered else None


def metrics(session: Session, viewer: Viewer) -> dict[str, Any]:
    """Measured from the stored traces. A ticket is a complaint case with at least one turn."""
    stmt = (
        select(AgentTrace)
        .join(ConversationSession, ConversationSession.id == AgentTrace.conversation_session_id)
        .where(ConversationSession.workspace_id == viewer.workspace_id)
    )
    if viewer.role == "CUSTOMER":
        stmt = stmt.where(ConversationSession.customer_account_id == viewer.account_id)
    traces = [t for t in session.scalars(stmt) if t.latency_ms is not None]
    latencies = sorted(t.latency_ms for t in traces if t.latency_ms is not None)
    tickets = len({t.complaint_case_id for t in traces if t.complaint_case_id})
    prompt = sum(t.prompt_tokens for t in traces)
    completion = sum(t.completion_tokens for t in traces)
    costs = [cost_usd(t.model_id, t.prompt_tokens, t.completion_tokens) for t in traces]
    priced = sum((c for c in costs if c is not None), Decimal(0))
    models: dict[str, int] = {}
    for t in traces:
        models[t.model_id or "unknown"] = models.get(t.model_id or "unknown", 0) + 1
    return {
        "turns": len(traces),
        "tickets": tickets,
        "p50_ms": _percentile(latencies, 50),
        "p95_ms": _percentile(latencies, 95),
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "tokens_per_ticket": round((prompt + completion) / tickets) if tickets else None,
        "cost_usd": _money_string(priced),
        "cost_usd_per_ticket": _money_string(priced / tickets) if tickets else None,
        "unpriced_turns": sum(c is None for c in costs),
        "models": models,
        "prices": {
            "source": PRICE_SOURCE,
            "as_of": PRICES_AS_OF,
            "usd_per_million": {m: [str(i), str(o)] for m, (i, o) in PRICES.items()},
        },
    }
