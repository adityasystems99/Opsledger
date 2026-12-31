"""The eligibility rules of POL-01 to POL-10, applied to one claim on one order.

Every limit and fee is read from the resolved policy clauses, and the clauses read are the
citations. Where the corpus does not settle a case the answer is NEEDS_REVIEW, not a guess.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal

from app.domain.enums import RefundReason, ShipmentStatus
from app.domain.money import ZERO, money, share_of_line
from app.policy.corpus import ParamValue
from app.policy.temporal import (
    INDIA,
    CaseScope,
    ParameterStatus,
    PolicyResolver,
    ResolvedPolicy,
    governing_date_for,
)
from app.rules.model import (
    Claim,
    Decision,
    LineFacts,
    OrderFacts,
    Quote,
    QuoteLine,
)

RR, SS = RefundReason, ShipmentStatus
_NOT_DISPATCHED = (None, SS.LABEL_CREATED.value, SS.CANCELLED.value)


class _Review(Exception):
    """A rule the engine needs is missing or unresolved."""


@dataclass
class _Line:
    """The outcome for one claimed line."""

    facts: LineFacts
    decision: Decision
    reasons: list[str] = field(default_factory=list)
    units: int = 0
    held: int = 0
    amount: Decimal = ZERO
    pickup_fee: Decimal = ZERO
    restocking_fee: Decimal = ZERO
    conditions: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


class _Case:
    def __init__(self, facts: OrderFacts, claim: Claim, resolver: PolicyResolver) -> None:
        self.facts = facts
        self.claim = claim
        self.resolver = resolver
        self.governing = governing_date_for(facts.placed_at)
        self.cited: set[str] = set()
        self.now = datetime.combine(facts.today, time(12, 0), INDIA)

    def cite(self, *clause_ids: str) -> None:
        live = {c.clause_id for c in self.resolver.clauses}
        unknown = set(clause_ids) - live
        if unknown:
            raise _Review(f"policy clause {sorted(unknown)[0]} is not in the corpus")
        self.cited.update(clause_ids)

    def policy(self, category: str) -> ResolvedPolicy:
        scope = CaseScope(
            region=self.facts.region,
            tier=self.facts.tier,
            category=category,
            reason=self.claim.reason.value,
        )
        return self.resolver.resolve(self.governing, scope)

    def param(
        self, policy: ResolvedPolicy, key: str, *, required: bool = True
    ) -> ParamValue | None:
        found = policy.parameter(key)
        if found.status == ParameterStatus.UNRESOLVED:
            raise _Review(f"the policies do not settle {key}")
        if found.status == ParameterStatus.ABSENT:
            if required:
                raise _Review(f"no policy in force sets {key}")
            return None
        if found.clause_id is not None:
            self.cite(found.clause_id)
        return found.value

    def number(self, policy: ResolvedPolicy, key: str) -> int:
        value = self.param(policy, key)
        return int(str(value))

    def days_since(self, moment: datetime) -> int:
        return (self.facts.today - moment.astimezone(INDIA).date()).days


def _claimed_lines(case: _Case) -> list[tuple[LineFacts, int]]:
    by_number = {line.line_number: line for line in case.facts.lines}
    if not case.claim.lines:
        return [
            (line, line.quantity - line.units_refunded)
            for line in case.facts.lines
            if line.quantity > line.units_refunded
        ]
    claimed: dict[int, int] = {}
    for item in case.claim.lines:
        if item.line_number not in by_number or item.quantity < 1:
            raise ValueError(f"line {item.line_number} with quantity {item.quantity} is invalid")
        claimed[item.line_number] = claimed.get(item.line_number, 0) + item.quantity
    return [(by_number[n], q) for n, q in sorted(claimed.items())]


def _ineligible(line: LineFacts, reason: str) -> _Line:
    return _Line(line, Decision.INELIGIBLE, [reason])


def _review(line: LineFacts, reason: str) -> _Line:
    return _Line(line, Decision.NEEDS_REVIEW, [reason])


def _payable(
    case: _Case, line: LineFacts, claimed: int, available: int, reasons: list[str]
) -> _Line:
    """Price up to ``available`` units of a line, applying the cumulative caps (POL-07-3.1)."""
    remaining = line.quantity - line.units_refunded
    units = min(claimed, remaining, available)
    if claimed > remaining:
        case.cite("POL-07-3.1")
        reasons.append(f"only {remaining} unit(s) of {line.name} have not already been refunded")
    if units <= 0:
        return _Line(
            line, Decision.INELIGIBLE, reasons or [f"nothing left to refund on {line.name}"]
        )
    case.cite("POL-07-1.1", "POL-07-1.2", "POL-07-1.3")
    amount = share_of_line(line.line_total, line.quantity, line.units_refunded, units)
    decision = Decision.ELIGIBLE if units == claimed else Decision.PARTIAL
    return _Line(line, decision, reasons, units=units, held=claimed - units, amount=amount)


def _change_of_mind(case: _Case, line: LineFacts, claimed: int) -> _Line:
    policy = case.policy(line.category)
    if case.param(policy, "returnable", required=False) is False:
        return _ineligible(line, f"{line.name} is perishable and cannot be returned")
    if line.delivered_at is None:
        return _ineligible(
            line, f"{line.name} has not been delivered; ask to cancel it if it has not shipped"
        )
    window = case.number(policy, "return_window_days")
    extension = case.param(policy, "return_window_extension_days", required=False)
    window += int(str(extension or 0))
    elapsed = case.days_since(line.delivered_at)
    if elapsed > window:
        return _ineligible(
            line,
            f"{line.name} was delivered {elapsed} days ago; the return window is {window} days",
        )
    if line.category == "PERSONAL_CARE":
        if case.claim.seal_intact is None:
            return _Line(
                line, Decision.NEEDS_INFO, ["is the seal unbroken?"], missing=["seal_intact"]
            )
        if not case.claim.seal_intact:
            return _ineligible(line, "opened personal care products cannot be returned")
    if line.category == "ELECTRONICS" and case.claim.opened is None:
        return _Line(line, Decision.NEEDS_INFO, ["has the item been opened?"], missing=["opened"])

    result = _payable(case, line, claimed, claimed, [f"within the {window}-day return window"])
    if not result.units:
        return result
    case.cite("POL-01-3.1", "POL-01-3.2")
    result.conditions.append(f"{line.name}: unused, in original packaging, tags attached")
    if line.category == "ELECTRONICS" and case.claim.opened:
        bps = case.number(policy, "restocking_fee_bps")
        result.restocking_fee = money(line.unit_price * bps / Decimal(10000)) * result.units
    fee = case.param(policy, "return_pickup_fee_amount", required=False)
    result.pickup_fee = money(str(fee or 0))
    return result


def _damaged_or_wrong(case: _Case, line: LineFacts, claimed: int) -> _Line:
    policy = case.policy(line.category)
    if policy.has_unresolved_conflict:
        clash = [c for c in policy.conflicts if c.winner is None]
        ids = sorted({x for c in clash for x in (c.clause_a, c.clause_b)})
        case.cite(*ids)
        return _review(line, f"{' and '.join(ids)} conflict and neither takes precedence")
    if case.param(policy, "returnable", required=False) is False:
        return _ineligible(line, f"{line.name} is perishable and cannot be refunded once delivered")
    if line.delivered_at is None:
        return _ineligible(line, f"{line.name} has not been delivered")
    damaged = case.claim.reason == RR.DAMAGED
    if damaged:
        hours = case.number(policy, "report_within_hours")
        reported = line.claim_reported_at or case.now
        if reported - line.delivered_at > timedelta(hours=hours):
            return _review(line, f"reported more than {hours} hours after delivery")
        case.cite("POL-04-1.2")
    case.cite("POL-07-2.2")
    if line.supported_quantity is None or line.supported_quantity == 0:
        if damaged:
            case.cite("POL-04-1.1", "POL-04-1.3")
        return _Line(
            line,
            Decision.NEEDS_EVIDENCE,
            ["a photo of the item and of the outer packaging must be checked by a reviewer"],
            held=claimed,
        )
    supported = max(line.supported_quantity - line.units_refunded, 0)
    reasons = []
    if supported < claimed:
        if damaged:
            case.cite("POL-04-1.3")
        reasons.append(f"evidence supports {supported} of {claimed} unit(s); the rest are held")
    return _payable(case, line, claimed, supported, reasons)


def _defective(case: _Case, line: LineFacts, claimed: int) -> _Line:
    policy = case.policy(line.category)
    if case.param(policy, "returnable", required=False) is False:
        return _ineligible(line, f"{line.name} is perishable and cannot be refunded once delivered")
    if line.delivered_at is None:
        return _ineligible(line, f"{line.name} has not been delivered")
    window = case.number(policy, "doa_window_days")
    elapsed = case.days_since(line.delivered_at)
    if elapsed > window:
        if line.category in ("ELECTRONICS", "APPLIANCES"):
            case.cite("POL-04-2.2")
            return _review(line, "outside the early-defect period: warranty repair comes first")
        return _review(line, f"reported {elapsed} days after delivery; the limit is {window}")
    if line.supported_quantity == 0:
        return _review(line, "an assessment did not confirm the defect")
    result = _payable(case, line, claimed, claimed, [f"reported within {window} days of delivery"])
    result.conditions.append(f"{line.name}: the defect must be confirmed")
    return result


def _not_received(case: _Case, line: LineFacts, claimed: int) -> _Line:
    policy = case.policy(line.category)
    if line.delivered_at is not None:
        case.cite("POL-02-3.2", "POL-10-3.1")
        return _review(line, "tracking shows delivery: carrier investigation and human review")
    if line.dispatched_at is None:
        return _ineligible(line, f"{line.name} has not been dispatched")
    limit = case.number(policy, "no_scan_lost_days")
    last = line.last_scan_at or line.dispatched_at
    if line.shipment_status != SS.LOST.value and case.days_since(last) < limit:
        return _ineligible(line, f"still in transit; it is treated as lost after {limit} days")
    return _payable(case, line, claimed, claimed, ["the shipment is lost"])


def _cancellation(case: _Case, line: LineFacts, claimed: int) -> _Line:
    policy = case.policy(line.category)
    if line.dispatched_at is not None or line.shipment_status not in _NOT_DISPATCHED:
        case.cite("POL-08-1.2")
        return _ineligible(line, f"{line.name} has been dispatched and cannot be cancelled")
    if line.category == "PERISHABLE" and line.units_cancelled < claimed:
        hours = case.number(policy, "perishable_cancel_window_hours")
        if case.now - case.facts.placed_at > timedelta(hours=hours):
            return _ineligible(line, f"perishables can be cancelled only within {hours} hours")
    case.cite("POL-08-1.1")
    return _payable(case, line, claimed, claimed, ["not dispatched"])


def _severe_delay(case: _Case, line: LineFacts, claimed: int) -> _Line:
    policy = case.policy(line.category)
    days = case.number(policy, "severe_delay_days")
    if line.delivered_at is None and line.promised_date is not None:
        late = (case.facts.today - line.promised_date).days
        if late >= days:
            return _payable(
                case, line, claimed, claimed, [f"undelivered {late} days after promise"]
            )
    return _ineligible(line, f"items can be cancelled for delay only after {days} days undelivered")


_HANDLERS = {
    RR.CHANGE_OF_MIND: _change_of_mind,
    RR.DAMAGED: _damaged_or_wrong,
    RR.WRONG_ITEM: _damaged_or_wrong,
    RR.DEFECTIVE: _defective,
    RR.NOT_RECEIVED: _not_received,
    RR.CANCELLATION: _cancellation,
}


def _late_shipping(case: _Case) -> Quote | None:
    """Late delivery refunds the shipping fee only (POL-02-2.1, POL-05-2.1). None means the
    items are still undelivered, so the severe-delay rule may apply."""
    lines = case.facts.lines
    if any(line.delivered_at is None and line.units_cancelled < line.quantity for line in lines):
        return None
    policy = case.policy(lines[0].category)
    threshold = case.number(policy, "late_threshold_days")
    late = max(
        (
            (line.delivered_at.astimezone(INDIA).date() - line.promised_date).days
            for line in lines
            if line.delivered_at is not None and line.promised_date is not None
        ),
        default=0,
    )
    if late <= threshold:
        return _finish(case, Decision.INELIGIBLE, [f"not more than {threshold} days late"])
    if case.facts.shipping_amount <= 0:
        return _finish(case, Decision.INELIGIBLE, ["no shipping fee was charged on this order"])
    if case.facts.shipping_refunded:
        return _finish(case, Decision.INELIGIBLE, ["the shipping fee has already been refunded"])
    amount = min(case.facts.shipping_amount, case.facts.amount_paid - case.facts.amount_committed)
    if amount <= 0:
        return _finish(case, Decision.INELIGIBLE, ["nothing is left to refund on this order"])
    return _finish(
        case,
        Decision.ELIGIBLE,
        [f"delivered {late} days after the promised date"],
        amount=amount,
        shipping_refund=amount,
    )


def _finish(case: _Case, decision: Decision, reasons: Iterable[str], **fields: object) -> Quote:
    return Quote(
        decision=decision,
        reasons=tuple(dict.fromkeys(reasons)),
        citations=tuple(sorted(case.cited)),
        governing_date=case.governing,
        **fields,  # type: ignore[arg-type]
    )


def _combine(case: _Case, results: list[_Line]) -> Quote:
    reasons = [r for line in results for r in line.reasons]
    # Anything that needs a person or an answer holds the whole request.
    for blocking in (Decision.NEEDS_REVIEW, Decision.NEEDS_INFO):
        if any(r.decision == blocking for r in results):
            missing = tuple(dict.fromkeys(m for r in results for m in r.missing))
            return _finish(case, blocking, reasons, missing=missing)

    paid = [r for r in results if r.units > 0]
    if not paid:
        evidence = any(r.decision == Decision.NEEDS_EVIDENCE for r in results)
        outcome = Decision.NEEDS_EVIDENCE if evidence else Decision.INELIGIBLE
        return _finish(case, outcome, reasons)

    items = sum((r.amount for r in paid), ZERO)
    restocking = sum((r.restocking_fee for r in paid), ZERO)
    pickup = max((r.pickup_fee for r in paid), default=ZERO)  # once per return

    # Shipping returns only when our failure leaves nothing of the order unrefunded.
    units = {r.facts.line_number: r.units for r in paid}
    everything = all(
        line.units_refunded + units.get(line.line_number, 0) >= line.quantity
        for line in case.facts.lines
    )
    shipping = ZERO
    if (
        everything
        and case.claim.reason != RR.CHANGE_OF_MIND
        and not case.facts.shipping_refunded
        and case.facts.shipping_amount > 0
    ):
        shipping = case.facts.shipping_amount
        case.cite("POL-07-2.1")

    total = max(items + shipping - pickup - restocking, ZERO)
    left = max(case.facts.amount_paid - case.facts.amount_committed, ZERO)
    if total > left:
        total = left
        case.cite("POL-07-3.1")
        reasons.append("reduced to what remains of the amount paid")
    if total <= 0:
        if case.facts.amount_paid <= 0:
            reasons.append("no payment has been collected for this order")
        return _finish(case, Decision.INELIGIBLE, reasons)

    partial = any(r.decision != Decision.ELIGIBLE for r in results)
    return _finish(
        case,
        Decision.PARTIAL if partial else Decision.ELIGIBLE,
        reasons,
        amount=money(total),
        lines=tuple(
            QuoteLine(r.facts.line_number, r.facts.name, r.units, r.amount, r.held) for r in paid
        ),
        shipping_refund=shipping,
        pickup_fee=pickup,
        restocking_fee=restocking,
        conditions=tuple(c for r in paid for c in r.conditions),
        requires_cancellation=case.claim.reason == RR.CANCELLATION
        and any(r.facts.units_cancelled < r.units for r in paid),
    )


def assess(facts: OrderFacts, claim: Claim, resolver: PolicyResolver) -> Quote:
    """Decide eligibility and compute the refund. Pure: the same inputs give the same quote."""
    case = _Case(facts, claim, resolver)
    case.cite("POL-10-2.2")
    try:
        if facts.investigation_triggers:
            # The customer is not told which signal fired (POL-03-3.1).
            case.cite("POL-03-2.1", "POL-03-3.1")
            return _finish(case, Decision.NEEDS_REVIEW, ["this case needs a reviewer first"])
        if claim.reason == RR.DELAYED_DELIVERY:
            late = _late_shipping(case)
            if late is not None:
                return late
        handler = _HANDLERS.get(claim.reason, _severe_delay)
        claimed = _claimed_lines(case)
        if not claimed:
            case.cite("POL-07-3.1")
            return _finish(case, Decision.INELIGIBLE, ["every unit has already been refunded"])
        return _combine(case, [handler(case, line, quantity) for line, quantity in claimed])
    except _Review as exc:
        return _finish(case, Decision.NEEDS_REVIEW, [str(exc)])
