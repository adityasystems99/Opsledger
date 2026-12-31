"""Read models for the dashboard. Everything is scoped to the viewer's workspace, and a
customer only ever sees their own account."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import Viewer
from app.db.models import (
    AgentToolEvent,
    AgentTrace,
    ApprovalRequest,
    AuditEvent,
    ClaimEvidence,
    ComplaintCase,
    ComplaintMessage,
    Customer,
    CustomerAccount,
    DamageClaim,
    Order,
    OrderItem,
    PolicyClause,
    ProductSnapshot,
    RefundRequest,
    RefundTransaction,
    SecurityEvent,
    TransactionEvent,
    Workspace,
)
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


def _clauses(session: Session, ids: list[str]) -> list[dict[str, str]]:
    return [
        {"id": c.clause_id, "heading": c.heading, "content": c.content}
        for c in session.scalars(
            select(PolicyClause)
            .where(PolicyClause.clause_id.in_(ids))
            .order_by(PolicyClause.clause_id)
        )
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
                "clauses": _clauses(session, document["citations"]),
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
    return {
        "case_id": str(case.id),
        "number": case.case_number,
        "state": case.state,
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
