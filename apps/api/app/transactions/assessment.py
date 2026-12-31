"""Evidence for a damage claim, and a reviewer's finding on it. Neither is a tool: a model
cannot add evidence or decide how many units it supports."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.audit import audit
from app.db.base import utcnow
from app.db.models import (
    ClaimAssessment,
    ClaimEvidence,
    ComplaintCase,
    DamageClaim,
    Order,
    OrderItem,
)
from app.db.session import session_scope
from app.domain.enums import (
    ActorType,
    AssessmentOutcome,
    AssessorType,
    DamageClaimStatus,
    DamageType,
    EvidenceType,
    MessageAuthor,
    RefundReason,
)
from app.tools.check_eligibility import check_eligibility
from app.tools.context import Principal
from app.tools.contracts import CheckEligibilityInput, CheckEligibilityResult, ItemClaim
from app.transactions.approval import ApprovalError, Reviewer


def add_evidence(
    session: Session, claim: DamageClaim, kind: EvidenceType, description: str
) -> None:
    """Metadata only: the demo stores no files and analyses no images."""
    digest = hashlib.sha256(f"{claim.id}/{kind.value}/{description}".encode()).hexdigest()
    if session.scalar(
        select(ClaimEvidence.id).where(
            ClaimEvidence.damage_claim_id == claim.id, ClaimEvidence.sha256 == digest
        )
    ):
        return
    session.add(
        ClaimEvidence(
            damage_claim_id=claim.id,
            evidence_type=kind.value,
            storage_uri=f"synthetic://evidence/{claim.id}/{digest[:12]}",
            sha256=digest,
            submitted_by_role=MessageAuthor.CUSTOMER.value,
            submitted_at=utcnow(),
            description=description[:500],
        )
    )


def assess_claim(
    factory: sessionmaker[Session],
    reviewer: Reviewer,
    claim_id: uuid.UUID,
    supported_quantity: int,
    notes: str,
) -> CheckEligibilityResult:
    """Record how many units the evidence supports, then re-run the rules on the claim."""
    with session_scope(factory) as session:
        claim = session.get(DamageClaim, claim_id, with_for_update=True)
        case = session.get(ComplaintCase, claim.complaint_case_id) if claim else None
        if claim is None or case is None or case.workspace_id != reviewer.workspace_id:
            raise ApprovalError("NOT_FOUND", "no such claim")
        if not 0 <= supported_quantity <= claim.claimed_quantity:
            raise ApprovalError("BAD_QUANTITY", "supported units must be within those claimed")
        outcome = (
            AssessmentOutcome.NOT_SUPPORTED
            if supported_quantity == 0
            else AssessmentOutcome.SUPPORTED
            if supported_quantity == claim.claimed_quantity
            else AssessmentOutcome.PARTIALLY_SUPPORTED
        )
        last = session.scalar(
            select(func.max(ClaimAssessment.sequence)).where(
                ClaimAssessment.damage_claim_id == claim.id
            )
        )
        session.add(
            ClaimAssessment(
                damage_claim_id=claim.id,
                sequence=(last or 0) + 1,
                assessor_type=AssessorType.HUMAN_REVIEWER.value,
                assessed_by=reviewer.reviewer_id,
                outcome=outcome.value,
                supported_quantity=supported_quantity,
                evidence_sufficient=supported_quantity > 0,
                policy_clause_ids=["POL-07-2.2"],
                notes=notes,
                risk_flags={},
                assessed_at=utcnow(),
            )
        )
        claim.status = DamageClaimStatus(outcome.value).value
        audit(
            session, reviewer.workspace_id, "CLAIM_ASSESSED", actor_type=ActorType.REVIEWER,
            actor_id=reviewer.reviewer_id, entity_type="damage_claim", entity_id=str(claim.id),
            payload={"supported": supported_quantity, "claimed": claim.claimed_quantity},
        )  # fmt: skip
        order = session.get_one(Order, claim.order_id)
        line = session.get_one(OrderItem, claim.order_item_id).line_number
        principal = Principal(reviewer.workspace_id, order.account_id, case_id=case.id)
        reason = (
            RefundReason.DAMAGED
            if claim.damage_type == DamageType.TRANSIT_DAMAGE.value
            else RefundReason.DEFECTIVE
        )
        request = CheckEligibilityInput(
            order_number=order.order_number,
            reason=reason,
            items=(ItemClaim(line_number=line, quantity=claim.claimed_quantity),),
        )
    with session_scope(factory) as session:
        return check_eligibility(session, principal, request)
