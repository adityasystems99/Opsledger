"""A visitor's own test orders, and what can be read or noted about an order.

Test orders are built by the same code as the seeded ones, so their prices, payment, ledger
entries and tracking history are consistent. Their numbers start with ``ORD-T-`` and they
exist only in the visitor's private demo workspace.

Scripted provider faults are not offered for them: a workspace holds one order per chaos
scenario, and the two seeded chaos orders already use both.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import audit
from app.db.models import (
    ApprovalRequest,
    Customer,
    CustomerAccount,
    Order,
    OrderItem,
    PaymentRecord,
    PolicyClause,
    ProductSnapshot,
    ProviderTransaction,
    RefundTransaction,
    Shipment,
    ShipmentEvent,
    Workspace,
)
from app.domain.enums import (
    ActorType,
    OrderStatus,
    PaymentMethod,
    RefundReason,
    ShipmentStatus,
    WorkspaceKind,
)
from app.domain.money import ZERO
from app.policy.ingest import load_clauses
from app.policy.temporal import PolicyResolver
from app.rules.engine import assess
from app.rules.model import Claim
from app.seed import catalog
from app.seed.builder import add_order, order_totals
from app.seed.scenarios import BUSINESS_DATE, OrderSpec, Ship
from app.tools.facts import load_facts, order_requests, refunded_units

TEST_PREFIX = "ORD-T-"
# What the test-order screen may raise refunds on: its own orders and the two chaos fixtures.
TEST_ORDER_PREFIXES = (TEST_PREFIX, "ORD-CHAOS-")
MAX_TEST_ORDERS = 10
NOTE_LIMIT = 500


class OrderError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Delivery(StrEnum):
    NOT_DISPATCHED = "NOT_DISPATCHED"
    IN_TRANSIT = "IN_TRANSIT"
    DELAYED = "DELAYED"
    DELIVERED = "DELIVERED"


def clean_note(text: str) -> str:
    """Trimmed, with no control characters other than line breaks."""
    text = text.replace("\r\n", "\n").strip()
    if any(ord(c) < 32 and c != "\n" for c in text):
        raise ValueError("the note contains characters that are not allowed")
    return text


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewItem(_Body):
    sku: str = Field(max_length=32)
    quantity: int = Field(ge=1, le=5)


class NewOrder(_Body):
    items: list[NewItem] = Field(min_length=1, max_length=5)
    delivery: Delivery = Delivery.DELIVERED
    delivered_days_ago: int = Field(default=3, ge=0, le=60)
    payment_method: PaymentMethod = PaymentMethod.CARD
    note: str = Field(default="", max_length=NOTE_LIMIT)

    _clean = field_validator("note")(clean_note)

    @model_validator(mode="after")
    def known_products(self) -> NewOrder:
        skus = [item.sku for item in self.items]
        if len(set(skus)) != len(skus):
            raise ValueError("list each product once and raise its quantity instead")
        unknown = set(skus) - {p.sku for p in catalog.PRODUCTS}
        if unknown:
            raise ValueError("unknown product")
        return self


class NewNote(_Body):
    note: str = Field(max_length=NOTE_LIMIT)

    _clean = field_validator("note")(clean_note)


class EligibilityQuestion(_Body):
    reason: RefundReason
    opened: bool | None = None
    seal_intact: bool | None = None


def _spec(number: str, customer_ref: str, body: NewOrder) -> OrderSpec:
    today = date.fromisoformat(BUSINESS_DATE)

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    lines = tuple(range(1, len(body.items) + 1))
    promised = None
    if body.delivery == Delivery.DELIVERED:
        dispatched = body.delivered_days_ago + 2
        ship = Ship(lines, ShipmentStatus.DELIVERED, ago(dispatched),
                    ago(body.delivered_days_ago))  # fmt: skip
        status, placed = OrderStatus.DELIVERED, ago(dispatched + 1)
    elif body.delivery == Delivery.NOT_DISPATCHED:
        ship = Ship(lines, ShipmentStatus.LABEL_CREATED)
        status, placed = OrderStatus.CONFIRMED, ago(1)
    elif body.delivery == Delivery.IN_TRANSIT:
        ship = Ship(lines, ShipmentStatus.IN_TRANSIT, ago(1))
        status, placed = OrderStatus.SHIPPED, ago(2)
    else:  # past its promised date and still moving
        promised = ago(12)
        ship = Ship(lines, ShipmentStatus.DELAYED, ago(15), promised=promised)
        status, placed = OrderStatus.SHIPPED, ago(16)
    return OrderSpec(
        number, customer_ref, f"{placed} 10:00",
        tuple((item.sku, item.quantity) for item in body.items), status, (ship,),
        body.payment_method, notes=body.note or None,
        tags=("visitor_test_order",),
    )  # fmt: skip


def preview(customer_ref: str, body: NewOrder) -> dict[str, Any]:
    """What the order would cost. Writes nothing."""
    spec = _spec(f"{TEST_PREFIX}PREVIEW", customer_ref, body)
    totals = order_totals(spec)
    names = {p.sku: p.name for p in catalog.PRODUCTS}
    ship = spec.shipments[0]
    return {
        "lines": [
            {"name": names[sku], "quantity": quantity, "amount": str(line.total)}
            for (sku, quantity), line in zip(spec.lines, totals.lines, strict=True)
        ],
        "shipping": str(totals.shipping),
        "tax": str(totals.tax),
        "total": str(totals.total),
        "placed_on": spec.placed[:10],
        "delivered_on": ship.delivered,
    }


def customer_ref_of(session: Session, account_id: uuid.UUID) -> str:
    return session.scalars(
        select(Customer.customer_ref)
        .join(CustomerAccount, CustomerAccount.customer_id == Customer.id)
        .where(CustomerAccount.id == account_id)
    ).one()


def create(
    session: Session,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    body: NewOrder,
    request_key: uuid.UUID,
) -> tuple[str, bool]:
    """Save a test order once. The order number comes from the request key, so sending the
    same confirmation again finds the order it already made."""
    # The lock makes two simultaneous confirmations take turns.
    workspace = session.get_one(Workspace, workspace_id, with_for_update={"key_share": True})
    if workspace.kind != WorkspaceKind.DEMO.value:
        raise OrderError(403, "test orders exist only in demo workspaces")
    digest = hashlib.sha256(f"{workspace_id}:{request_key}".encode()).hexdigest()
    number = f"{TEST_PREFIX}{digest[:8].upper()}"
    existing = find_order(session, workspace_id, number)
    if existing is not None:
        wanted = sorted((item.sku, item.quantity) for item in body.items)
        saved = sorted(
            session.execute(
                select(ProductSnapshot.sku, OrderItem.quantity)
                .join(ProductSnapshot, ProductSnapshot.id == OrderItem.product_snapshot_id)
                .where(OrderItem.order_id == existing.id)
            ).tuples()
        )
        if existing.account_id != account_id or saved != wanted:
            raise OrderError(409, "this request key was already used for a different order")
        return number, False
    made = session.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.workspace_id == workspace_id, Order.order_number.startswith(TEST_PREFIX))
    )
    if (made or 0) >= MAX_TEST_ORDERS:
        raise OrderError(
            409, f"a workspace holds at most {MAX_TEST_ORDERS} test orders; reset the demo"
        )
    add_order(session, workspace, _spec(number, customer_ref_of(session, account_id), body))
    audit(
        session, workspace_id, "TEST_ORDER_CREATED", actor_type=ActorType.CUSTOMER,
        actor_id=f"account:{account_id}", entity_type="order", entity_id=number,
    )  # fmt: skip
    return number, True


def find_order(
    session: Session, workspace_id: uuid.UUID, number: str, account_id: uuid.UUID | None = None
) -> Order | None:
    """An order of this workspace; with ``account_id``, only that customer's."""
    stmt = select(Order).where(Order.workspace_id == workspace_id, Order.order_number == number)
    if account_id is not None:
        stmt = stmt.where(Order.account_id == account_id)
    return session.scalar(stmt)


def set_note(session: Session, order: Order, account_id: uuid.UUID, note: str) -> None:
    """The delivery note is free text from a customer: stored as data, never an instruction."""
    if (order.customer_notes or "") == note:
        return
    order.customer_notes = note or None
    audit(
        session, order.workspace_id, "DELIVERY_NOTE_UPDATED", actor_type=ActorType.CUSTOMER,
        actor_id=f"account:{account_id}", entity_type="order", entity_id=order.order_number,
        payload={"characters": len(note)},
    )  # fmt: skip


def _iso(moment: datetime | date | None) -> str | None:
    return moment.isoformat() if moment else None


def detail(session: Session, order: Order) -> dict[str, Any]:
    """One order for display. Contact details, addresses, carrier notes and support notes
    are not sent."""
    account = session.get_one(CustomerAccount, order.account_id)
    customer = session.get_one(Customer, account.customer_id)
    requests = order_requests(session, order)
    units = refunded_units(session, requests)
    payment = session.scalars(
        select(PaymentRecord).where(PaymentRecord.order_id == order.id).limit(1)
    ).first()
    items = session.execute(
        select(OrderItem, ProductSnapshot.name)
        .join(ProductSnapshot, ProductSnapshot.id == OrderItem.product_snapshot_id)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.line_number)
    ).all()

    shipments = []
    for shipment in session.scalars(
        select(Shipment).where(Shipment.order_id == order.id).order_by(Shipment.shipment_number)
    ):
        events = session.scalars(
            select(ShipmentEvent)
            .where(ShipmentEvent.shipment_id == shipment.id)
            .order_by(ShipmentEvent.sequence)
        )
        shipments.append(
            {
                "number": shipment.shipment_number,
                "status": shipment.status,
                "carrier": shipment.carrier,
                "tracking_number": shipment.tracking_number,
                "promised_on": _iso(shipment.promised_delivery_date),
                "delivered_at": _iso(shipment.delivered_at),
                "events": [
                    {"status": e.status, "at": e.occurred_at.isoformat(), "place": e.location}
                    for e in events
                ],
            }
        )

    refunds = []
    for request in requests:
        txn = session.scalars(
            select(RefundTransaction).where(RefundTransaction.refund_request_id == request.id)
        ).one_or_none()
        approval = session.scalars(
            select(ApprovalRequest).where(ApprovalRequest.refund_request_id == request.id)
        ).one_or_none()
        amount = (
            request.approved_amount
            if request.approved_amount is not None
            else request.eligible_amount
        )
        refunds.append(
            {
                "case_id": str(request.complaint_case_id) if request.complaint_case_id else None,
                "quote_id": str(request.id),
                "number": request.request_number,
                "reason": request.reason,
                "status": request.status,
                "amount": str(amount or 0),
                "executed": str(request.executed_amount),
                "approval_status": approval.status if approval else None,
                "transaction_state": txn.state if txn else None,
                "attempts": txn.attempt_count if txn else 0,
                "reconciliation": txn.reconciliation_status if txn else None,
                "provider_reference": txn.provider_reference if txn else None,
                "provider_payments": provider_payments(session, order.workspace_id, request.id),
                "citations": list(request.eligibility_clause_ids or []),
            }
        )

    return {
        "order_number": order.order_number,
        "test_order": order.order_number.startswith(TEST_ORDER_PREFIXES),
        "status": order.status,
        "placed_at": order.placed_at.isoformat(),
        "customer": {
            "ref": customer.customer_ref,
            "name": customer.full_name,
            "tier": account.tier_code,
        },
        "total": str(order.total_amount),
        "shipping": str(order.shipping_amount),
        "payment": {
            "method": payment.method,
            "status": payment.status,
            "amount": str(payment.amount),
            "refunded": str(sum((r.executed_amount for r in requests), ZERO)),
        }
        if payment
        else None,
        "chaos": order.chaos_scenario,
        "items": [
            {
                "line_number": item.line_number,
                "name": name,
                "quantity": item.quantity,
                "line_total": str(item.line_total),
                "refunded_quantity": units.get(item.id, 0),
                "cancelled_quantity": item.quantity_cancelled,
            }
            for item, name in items
        ],
        "shipments": shipments,
        "refunds": refunds,
        "note": order.customer_notes or "",
    }


def provider_payments(session: Session, workspace_id: uuid.UUID, quote_id: uuid.UUID) -> int:
    """How many times the provider actually paid for this refund: never more than one."""
    return (
        session.scalar(
            select(func.count())
            .select_from(ProviderTransaction)
            .where(
                ProviderTransaction.workspace_id == workspace_id,
                ProviderTransaction.idempotency_key == f"refund:{quote_id}",
            )
        )
        or 0
    )


def clauses(session: Session, ids: list[str]) -> list[dict[str, str]]:
    """The text behind cited clause ids."""
    return [
        {"id": c.clause_id, "heading": c.heading, "content": c.content}
        for c in session.scalars(
            select(PolicyClause)
            .where(PolicyClause.clause_id.in_(ids))
            .order_by(PolicyClause.clause_id)
        )
    ]


def preview_eligibility(
    session: Session, order: Order, question: EligibilityQuestion
) -> dict[str, Any]:
    """What the rules would decide for the whole order. Read-only: no quote, nothing to
    approve, nothing recorded."""
    resolver = PolicyResolver(load_clauses(session))
    claim = Claim(reason=question.reason, opened=question.opened, seal_intact=question.seal_intact)
    quote = assess(load_facts(session, order, resolver), claim, resolver)
    return {
        "decision": quote.decision.value,
        "amount": str(quote.amount),
        "lines": [
            {
                "line_number": line.line_number,
                "name": line.name,
                "quantity": line.quantity,
                "amount": str(line.amount),
            }
            for line in quote.lines
        ],
        "shipping_refund": str(quote.shipping_refund),
        "pickup_fee": str(quote.pickup_fee),
        "restocking_fee": str(quote.restocking_fee),
        "reasons": list(quote.reasons),
        "conditions": list(quote.conditions),
        "missing": list(quote.missing),
        "citations": list(quote.citations),
        "clauses": clauses(session, list(quote.citations)),
    }
