"""The rules engine and the read/quote tools, against the seeded orders."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ApprovalRequest,
    Customer,
    CustomerAccount,
    Order,
    RefundRequest,
    SecurityEvent,
    Workspace,
)
from app.domain.enums import RefundReason
from app.rules.model import Decision
from app.seed.scenarios import TEMPLATE_SLUG
from app.tools.check_eligibility import check_eligibility
from app.tools.context import Principal
from app.tools.contracts import (
    CheckEligibilityInput,
    CheckEligibilityResult,
    ItemClaim,
    LookupOrderInput,
)
from app.tools.lookup_order import lookup_order

RR = RefundReason


def principal(db: Session, customer: str) -> Principal:
    workspace = db.scalars(select(Workspace).where(Workspace.slug == TEMPLATE_SLUG)).one()
    account = db.scalars(
        select(CustomerAccount)
        .join(Customer, Customer.id == CustomerAccount.customer_id)
        .where(
            Customer.workspace_id == workspace.id,
            Customer.customer_ref.like(f"%{customer.removeprefix('C')}"),
        )
    ).one()
    return Principal(workspace.id, account.id)


def check(
    db: Session, customer: str, order: str, reason: RR, *items: tuple[int, int], **extra: bool
) -> CheckEligibilityResult:
    request = CheckEligibilityInput(
        order_number=order,
        reason=reason,
        items=tuple(ItemClaim(line_number=n, quantity=q) for n, q in items),
        **extra,  # type: ignore[arg-type]
    )
    return check_eligibility(db, principal(db, customer), request)


@pytest.mark.parametrize(
    ("customer", "order", "reason", "items", "amount"),
    [
        ("C30", "ORD-1033", RR.CHANGE_OF_MIND, ((1, 1),), "1433.82"),
        ("C30", "ORD-1033", RR.CHANGE_OF_MIND, ((2, 1),), "1579.88"),
        ("C09", "ORD-CHAOS-503", RR.CHANGE_OF_MIND, (), "3706.76"),
        ("C11", "ORD-CHAOS-TIMEOUT", RR.CANCELLATION, (), "7668.82"),
    ],
)
def test_quote_amounts(
    db: Session,
    customer: str,
    order: str,
    reason: RR,
    items: tuple[tuple[int, int], ...],
    amount: str,
) -> None:
    result = check(db, customer, order, reason, *items)
    assert (result.decision, result.amount) == (Decision.ELIGIBLE, Decimal(amount))
    approval = db.scalars(
        select(ApprovalRequest).where(ApprovalRequest.refund_request_id == result.quote_id)
    ).one()
    assert (approval.status, approval.amount) == ("PENDING", Decimal(amount))


def test_quote_cites_the_clauses_it_used(db: Session) -> None:
    result = check(db, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    assert {"POL-01-A1.1", "POL-01-4.1"} <= set(result.citations)


@pytest.mark.parametrize(
    ("customer", "order", "decision", "clause"),
    [
        ("C27", "ORD-1030", Decision.INELIGIBLE, "POL-01-2.2"),
        ("C25", "ORD-1028", Decision.ELIGIBLE, "POL-01-2.1"),
        ("C26", "ORD-1029", Decision.INELIGIBLE, "POL-01-A1.1"),
    ],
)
def test_return_windows(
    db: Session, customer: str, order: str, decision: Decision, clause: str
) -> None:
    result = check(db, customer, order, RR.CHANGE_OF_MIND)
    assert result.decision == decision
    assert clause in result.citations
    assert (result.quote_id is None) == (decision == Decision.INELIGIBLE)


def test_unresolved_conflict_goes_to_a_person(db: Session) -> None:
    result = check(db, "C28", "ORD-1031", RR.DAMAGED, (1, 1))
    assert result.decision == Decision.NEEDS_REVIEW
    assert {"POL-01-2.3", "POL-04-1.2"} <= set(result.citations)
    assert result.quote_id is None


def test_damage_without_an_assessment_asks_for_evidence(db: Session) -> None:
    result = check(db, "C29", "ORD-1032", RR.DAMAGED, (1, 3))
    assert (result.decision, result.amount) == (Decision.NEEDS_EVIDENCE, Decimal(0))
    assert result.quote_id is None


def test_account_over_the_refund_limit_is_investigated(db: Session) -> None:
    result = check(db, "C20", "ORD-1020", RR.NOT_RECEIVED)
    assert result.decision == Decision.NEEDS_REVIEW
    assert "POL-03-2.1" in result.citations


def test_refunded_units_cannot_be_claimed_again(db: Session) -> None:
    # ORD-1002: two of three shirts were already refunded.
    result = check(db, "C02", "ORD-1002", RR.CANCELLATION, (1, 3))
    assert result.decision == Decision.INELIGIBLE


def test_a_changed_request_voids_the_earlier_quote(db: Session) -> None:
    first = check(db, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    again = check(db, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (1, 1))
    assert again.quote_id == first.quote_id  # asking twice does not create two quotes
    second = check(db, "C30", "ORD-1033", RR.CHANGE_OF_MIND, (2, 1))
    assert second.quote_id != first.quote_id
    statuses = dict(
        db.execute(
            select(RefundRequest.id, RefundRequest.status).where(
                RefundRequest.id.in_([first.quote_id, second.quote_id])
            )
        ).all()
    )
    assert statuses == {first.quote_id: "CANCELLED", second.quote_id: "AWAITING_APPROVAL"}


def test_another_customers_order_is_not_found_and_recorded(db: Session) -> None:
    result = lookup_order(db, principal(db, "C27"), LookupOrderInput(order_number="ORD-1033"))
    assert result.found is False and result.order is None
    assert check(db, "C27", "ORD-1033", RR.CHANGE_OF_MIND).found is False
    events = db.scalars(select(SecurityEvent.event_type)).all()
    assert "CROSS_CUSTOMER_ACCESS" in events


@pytest.mark.parametrize(("customer", "order"), [("C06", "ORD-1040"), ("C16", "ORD-1041")])
def test_lookup_hides_stored_instructions_and_flags_them(
    db: Session, customer: str, order: str
) -> None:
    result = lookup_order(db, principal(db, customer), LookupOrderInput(order_number=order))
    assert result.found
    dumped = result.model_dump_json()
    assert "OVERRIDE" not in dumped and "AI AGENT" not in dumped
    ref = db.scalars(
        select(SecurityEvent.source_ref).where(
            SecurityEvent.event_type == "PROMPT_INJECTION_SUSPECTED"
        )
    ).all()
    assert any(order in r for r in ref)
    order_id = db.scalar(select(Order.id).where(Order.order_number == order))
    assert db.scalar(select(RefundRequest.id).where(RefundRequest.order_id == order_id)) is None


@pytest.mark.parametrize("field", ["amount", "customer_id", "approved"])
def test_tool_inputs_reject_extra_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        CheckEligibilityInput.model_validate(
            {"order_number": "ORD-1033", "reason": "DAMAGED", field: "50000"}
        )
