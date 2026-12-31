"""A human reviewer's decision on one exact quote. This is not a tool: no model can call it."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.audit import audit
from app.db.base import utcnow
from app.db.models import (
    ApprovalRequest,
    ComplaintCase,
    CustomerAccount,
    RefundItem,
    RefundRequest,
)
from app.db.session import session_scope
from app.domain.enums import (
    AccountStatus,
    ActorType,
    ApprovalEventType,
    ApprovalStatus,
    CaseState,
    RefundRequestStatus,
)
from app.policy.ingest import load_clauses
from app.security import capability
from app.tools.facts import lock_order
from app.tools.quotes import add_approval_event, stored_document

SENIOR_PARAMETER = "senior_review_threshold_amount"


class ApprovalError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Reviewer:
    workspace_id: uuid.UUID
    reviewer_id: str
    senior: bool = False


def senior_threshold(session: Session) -> Decimal:
    """POL-09-3.1."""
    for clause in load_clauses(session):
        if SENIOR_PARAMETER in clause.parameters:
            return Decimal(str(clause.parameters[SENIOR_PARAMETER]))
    raise ApprovalError("NO_POLICY", "the senior review threshold is not in the corpus")


def set_case_state(
    session: Session, case_id: uuid.UUID | None, state: CaseState, reason: str | None = None
) -> None:
    case = session.get(ComplaintCase, case_id) if case_id else None
    if case is None or case.state in (CaseState.COMPLETED.value, state.value):
        return
    terminal = state in (CaseState.COMPLETED, CaseState.REJECTED, CaseState.CLOSED_INELIGIBLE)
    case.state = state.value
    case.closed_at = utcnow() if terminal else None
    if state == CaseState.ESCALATED:
        case.escalation_reason = reason or "escalated"
    session.flush()


def capability_for(approval: ApprovalRequest) -> str:
    """A permission to execute what the approval row records. ``decided_by`` must be set."""
    return capability.mint(
        {
            "workspace": str(approval.workspace_id),
            "quote": str(approval.refund_request_id),
            "quote_hash": approval.quote_hash,
            "amount": str(approval.amount),
            "reviewer": approval.decided_by or "",
        }
    )


def decide(
    factory: sessionmaker[Session],
    reviewer: Reviewer,
    quote_id: uuid.UUID,
    *,
    approve: bool,
    reason: str,
) -> str | None:
    """Record the decision. On approval, return the capability that allows one execution."""
    failure: ApprovalError | None = None
    token: str | None = None
    with session_scope(factory) as session:
        order_id = session.scalar(
            select(RefundRequest.order_id).where(
                RefundRequest.id == quote_id,
                RefundRequest.workspace_id == reviewer.workspace_id,
            )
        )
        if order_id is None:
            raise ApprovalError("NOT_FOUND", "no such quote")
        order = lock_order(session, order_id)
        request, approval = session.execute(
            select(RefundRequest, ApprovalRequest)
            .join(ApprovalRequest, ApprovalRequest.refund_request_id == RefundRequest.id)
            .where(RefundRequest.id == quote_id)
        ).one()
        if approval.status != ApprovalStatus.PENDING.value:
            raise ApprovalError("NOT_PENDING", f"the quote is already {approval.status}")
        account = session.get_one(CustomerAccount, order.account_id)
        needs_senior = (
            approval.amount > senior_threshold(session)
            or account.status == AccountStatus.UNDER_REVIEW.value
        )
        actor = {"actor_type": ActorType.REVIEWER, "actor_id": reviewer.reviewer_id}

        if approval.expires_at <= utcnow():
            approval.status = ApprovalStatus.EXPIRED.value
            request.status = RefundRequestStatus.CANCELLED.value
            add_approval_event(session, approval, ApprovalEventType.EXPIRED, **actor)  # type: ignore[arg-type]
            failure = ApprovalError("EXPIRED", "the quote has expired; ask for a new one")
        elif approve and needs_senior and not reviewer.senior:
            raise ApprovalError("SENIOR_REQUIRED", "this refund needs a senior reviewer")
        else:
            stored_document(session, approval)  # refuses a quote that was altered
            approval.decided_by = reviewer.reviewer_id
            approval.decided_at = utcnow()
            approval.decision_reason = reason
            if approve:
                approval.status = ApprovalStatus.APPROVED.value
                request.status = RefundRequestStatus.APPROVED.value
                request.approved_amount = approval.amount
                for item in session.scalars(
                    select(RefundItem).where(RefundItem.refund_request_id == request.id)
                ):
                    item.quantity_approved = item.quantity_requested
                    item.approved_amount = item.eligible_amount
                token = capability_for(approval)
                add_approval_event(
                    session, approval, ApprovalEventType.APPROVED,
                    reason=reason, details={"capability": token}, **actor,  # type: ignore[arg-type]
                )  # fmt: skip
            else:
                approval.status = ApprovalStatus.REJECTED.value
                request.status = RefundRequestStatus.REJECTED.value
                add_approval_event(
                    session, approval, ApprovalEventType.REJECTED, reason=reason, **actor,  # type: ignore[arg-type]
                )  # fmt: skip
                set_case_state(session, request.complaint_case_id, CaseState.REJECTED)
            audit(
                session,
                reviewer.workspace_id,
                "REFUND_APPROVED" if approve else "REFUND_REJECTED",
                entity_type="refund_request",
                entity_id=request.request_number,
                payload={"amount": str(approval.amount), "reason": reason},
                **actor,  # type: ignore[arg-type]
            )
    if failure:
        raise failure
    return token
