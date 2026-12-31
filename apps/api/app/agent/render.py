"""Customer-facing wording, built from records. No model writes an amount or a decision."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.tools.contracts import CheckEligibilityResult, OrderView


def rupees(amount: Decimal | str) -> str:
    return f"₹{Decimal(amount):,.2f}"


def _cites(ids: tuple[str, ...] | list[str]) -> str:
    return f" [{', '.join(ids)}]" if ids else ""


def quote_reply(result: CheckEligibilityResult) -> str:
    reasons = "; ".join(result.reasons)
    opening = reasons[:1].upper() + reasons[1:]
    decision = result.decision.value if result.decision else ""
    if decision in ("ELIGIBLE", "PARTIAL"):
        parts = [f"{line.quantity} x {line.name} {rupees(line.amount)}" for line in result.lines]
        if result.shipping_refund:
            parts.append(f"shipping {rupees(result.shipping_refund)}")
        if result.pickup_fee:
            parts.append(f"less pickup fee {rupees(result.pickup_fee)}")
        if result.restocking_fee:
            parts.append(f"less restocking fee {rupees(result.restocking_fee)}")
        held = sum(line.held_quantity for line in result.lines)
        note = f" {held} unit(s) are held until there is evidence for them." if held else ""
        return (
            f"You are eligible for a refund of {rupees(result.amount)} ({', '.join(parts)}). "
            f"{opening}.{note} A reviewer must approve it before any money moves; nothing has "
            f"been refunded yet.{_cites(result.citations)}"
        )
    if decision == "NEEDS_INFO":
        return f"Before I can check this: {reasons}"
    if decision == "NEEDS_EVIDENCE":
        return f"I need evidence before I can quote a refund: {reasons}.{_cites(result.citations)}"
    if decision == "NEEDS_REVIEW":
        return (
            f"I can't decide this automatically, so I have passed it to a reviewer: {reasons}."
            f"{_cites(result.citations)}"
        )
    if decision == "INELIGIBLE":
        return f"This isn't eligible for a refund: {reasons}.{_cites(result.citations)}"
    return f"I couldn't check that: {reasons}."


def status_reply(order: OrderView) -> str:
    items = []
    for item in order.items:
        state = (item.shipment_status or "not shipped").replace("_", " ").lower()
        items.append(f"{item.quantity} x {item.name}: {state}")
    refunds = [
        f"{r.number} {r.status.replace('_', ' ').lower()}"
        + (f" {rupees(r.amount)}" if r.amount is not None else "")
        for r in order.refunds
    ]
    tail = f" Refunds: {'; '.join(refunds)}." if refunds else " No refunds on this order."
    return f"{order.order_number} ({order.status.lower()}). {'; '.join(items)}.{tail}"


def abstain() -> str:
    return (
        "I don't know: our policies don't answer that, and I won't guess. I have passed your "
        "question to a person."
    )


def clause_numbers_supported(answer: str, clauses: list[dict[str, Any]]) -> bool:
    """Every number in the answer must appear in a cited clause."""
    import re

    def numbers(text: str) -> set[str]:
        return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}

    plain = re.sub(r"POL-\d\d(-[A-Z]?\d+(\.\d+)*)?", " ", answer)
    return numbers(plain) <= set().union(*(numbers(c["text"]) for c in clauses), set())
