"""Tool 2: decide eligibility and, if something is owed, put a quote up for approval.

It writes a quote; it moves no money. The amount comes from the rules engine alone.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.audit import audit
from app.db.base import utcnow
from app.domain.enums import ActorType
from app.policy.ingest import load_clauses
from app.policy.temporal import PolicyResolver
from app.rules.engine import assess
from app.rules.model import QUOTABLE, Claim, ClaimLine
from app.tools.context import Principal
from app.tools.contracts import CheckEligibilityInput, CheckEligibilityResult, QuoteLineView
from app.tools.facts import load_facts, owned_order
from app.tools.quotes import (
    create_quote,
    open_quotes,
    quote_document,
    quote_hash,
    void_quote,
)


def check_eligibility(
    session: Session, principal: Principal, request: CheckEligibilityInput
) -> CheckEligibilityResult:
    # The row lock serialises concurrent quotes for one order.
    order = owned_order(session, principal, request.order_number, lock=True)
    if order is None:
        return CheckEligibilityResult(found=False)

    resolver = PolicyResolver(load_clauses(session))
    claim = Claim(
        reason=request.reason,
        lines=tuple(ClaimLine(i.line_number, i.quantity) for i in request.items),
        refund_method=request.refund_method,
        opened=request.opened,
        seal_intact=request.seal_intact,
    )
    try:
        quote = assess(load_facts(session, order, resolver), claim, resolver)
    except ValueError as exc:  # a line the order does not have
        return CheckEligibilityResult(found=True, reasons=(str(exc),))

    quote_id = expires_at = None
    document = quote_document(order, request.reason, request.refund_method, quote)
    reused = False
    for previous, approval in open_quotes(session, order):
        same = approval.quote_hash == quote_hash(document) and approval.expires_at > utcnow()
        if same and quote.decision in QUOTABLE and not reused:
            quote_id, expires_at, reused = previous.id, approval.expires_at, True
        else:
            void_quote(session, previous, approval, "the request changed")
    if quote.decision in QUOTABLE and not reused:
        created, approval = create_quote(session, order, document, quote, case_id=principal.case_id)
        quote_id, expires_at = created.id, approval.expires_at

    audit(
        session,
        principal.workspace_id,
        "ELIGIBILITY_ASSESSED",
        actor_type=ActorType.SYSTEM,
        actor_id="system:rules-engine",
        entity_type="order",
        entity_id=order.order_number,
        payload={
            "requested_by": principal.actor_id,
            "reason": request.reason.value,
            "decision": quote.decision.value,
            "amount": str(quote.amount),
            "citations": list(quote.citations),
            "quote_id": str(quote_id) if quote_id else None,
        },
    )
    return CheckEligibilityResult(
        found=True,
        decision=quote.decision,
        quote_id=quote_id,
        amount=quote.amount,
        lines=tuple(
            QuoteLineView(
                line_number=line.line_number,
                name=line.name,
                quantity=line.quantity,
                amount=line.amount,
                held_quantity=line.held_quantity,
            )
            for line in quote.lines
        ),
        shipping_refund=quote.shipping_refund,
        pickup_fee=quote.pickup_fee,
        restocking_fee=quote.restocking_fee,
        reasons=quote.reasons,
        citations=quote.citations,
        conditions=quote.conditions,
        missing=quote.missing,
        expires_at=expires_at,
    )
