"""Read the facts the rules engine needs from the database. Free-text fields are never read."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Address,
    ClaimAssessment,
    ClaimEvidence,
    CustomerAccount,
    DamageClaim,
    Order,
    OrderItem,
    PaymentRecord,
    ProductSnapshot,
    RefundItem,
    RefundRequest,
    Shipment,
    ShipmentEvent,
    Workspace,
)
from app.domain.enums import (
    AccountStatus,
    PaymentStatus,
    RefundReason,
    RefundRequestStatus,
    ShipmentStatus,
)
from app.domain.money import ZERO
from app.policy.temporal import INDIA, PolicyResolver
from app.rules.model import LineFacts, OrderFacts
from app.tools.context import Principal

_NOT_COMMITTED = (
    RefundRequestStatus.REJECTED.value,
    RefundRequestStatus.CANCELLED.value,
    RefundRequestStatus.INELIGIBLE.value,
)
_NOT_SCANS = (ShipmentStatus.LOST.value, ShipmentStatus.DELAYED.value,
              ShipmentStatus.CANCELLED.value)  # fmt: skip


def owned_order(
    session: Session, principal: Principal, order_number: str, *, lock: bool = False
) -> Order | None:
    """The order, only if it belongs to the principal's account and workspace."""
    stmt = select(Order).where(
        Order.workspace_id == principal.workspace_id,
        Order.account_id == principal.account_id,
        Order.order_number == order_number,
    )
    return session.scalar(stmt.with_for_update(key_share=True) if lock else stmt)


def lock_order(session: Session, order_id: uuid.UUID) -> Order:
    """Every transaction that touches an order's money takes this lock first. NO KEY UPDATE,
    so it does not block the foreign-key checks of rows that point at the order."""
    return session.get_one(Order, order_id, with_for_update={"key_share": True})


def order_requests(session: Session, order: Order) -> list[RefundRequest]:
    return list(
        session.scalars(
            select(RefundRequest)
            .where(RefundRequest.order_id == order.id)
            .order_by(RefundRequest.requested_at, RefundRequest.request_number)
        )
    )


def committed(requests: list[RefundRequest]) -> list[RefundRequest]:
    """Requests whose money is refunded or promised. An escalated one stays counted until a
    person closes it, because its provider outcome may be unknown."""
    return [r for r in requests if r.approved_amount is not None and r.status not in _NOT_COMMITTED]


def refunded_units(session: Session, requests: list[RefundRequest]) -> dict[object, int]:
    # Every refunded unit counts, whatever the reason. A severe-delay refund pays for items;
    # late-shipping compensation has no items, so it adds nothing here.
    ids = [r.id for r in committed(requests)]
    units: dict[object, int] = defaultdict(int)
    for item in session.scalars(select(RefundItem).where(RefundItem.refund_request_id.in_(ids))):
        units[item.order_item_id] += item.quantity_approved or 0
    return units


def _shipping_compensated(session: Session, done: list[RefundRequest]) -> bool:
    """Whether the shipping fee was already paid back as late-delivery compensation."""
    late = {r.id for r in done if r.reason == RefundReason.DELAYED_DELIVERY.value}
    with_items = set(
        session.scalars(
            select(RefundItem.refund_request_id).where(RefundItem.refund_request_id.in_(late))
        )
    )
    return bool(late - with_items)


def captured_payment(session: Session, order: Order) -> PaymentRecord | None:
    return session.scalar(
        select(PaymentRecord)
        .where(
            PaymentRecord.order_id == order.id,
            PaymentRecord.status == PaymentStatus.CAPTURED.value,
        )
        .order_by(PaymentRecord.captured_at)
        .limit(1)
    )


def _investigation_triggers(
    session: Session,
    account: CustomerAccount,
    order: Order,
    workspace: Workspace,
    resolver: PolicyResolver,
) -> tuple[str, ...]:
    """POL-03-2.1."""
    triggers = []
    if account.status == AccountStatus.UNDER_REVIEW.value:
        triggers.append("account_under_review")
    clause = next((c for c in resolver.clauses if c.clause_id == "POL-03-2.1"), None)
    limit = int(str(clause.parameters["max_refunds_per_90_days"])) if clause else 3
    since = datetime.combine(
        workspace.business_date - timedelta(days=90), datetime.min.time(), INDIA
    )
    recent = session.scalars(
        select(RefundRequest.id)
        .join(Order, Order.id == RefundRequest.order_id)
        .where(
            Order.account_id == account.id,
            RefundRequest.requested_at >= since,
            RefundRequest.status != RefundRequestStatus.CANCELLED.value,
        )
    ).all()
    if len(recent) > limit:
        triggers.append("refund_frequency")
    mine = (
        select(ClaimEvidence.sha256)
        .join(DamageClaim, DamageClaim.id == ClaimEvidence.damage_claim_id)
        .where(DamageClaim.order_id == order.id)
    )
    reused = session.scalar(
        select(ClaimEvidence.id)
        .join(DamageClaim, DamageClaim.id == ClaimEvidence.damage_claim_id)
        .where(ClaimEvidence.sha256.in_(mine), DamageClaim.order_id != order.id)
        .limit(1)
    )
    if reused is not None:
        triggers.append("reused_evidence")
    return tuple(triggers)


def load_facts(session: Session, order: Order, resolver: PolicyResolver) -> OrderFacts:
    workspace = session.get_one(Workspace, order.workspace_id)
    account = session.get_one(CustomerAccount, order.account_id)
    address = session.get_one(Address, order.shipping_address_id)
    requests = order_requests(session, order)
    units = refunded_units(session, requests)

    claims: dict[object, tuple[datetime, int | None]] = {}
    for claim in session.scalars(select(DamageClaim).where(DamageClaim.order_id == order.id)):
        latest = session.scalar(
            select(ClaimAssessment.supported_quantity)
            .where(ClaimAssessment.damage_claim_id == claim.id)
            .order_by(ClaimAssessment.sequence.desc())
            .limit(1)
        )
        claims[claim.order_item_id] = (claim.reported_at, latest)

    lines = []
    rows = session.execute(
        select(OrderItem, ProductSnapshot, Shipment)
        .join(ProductSnapshot, ProductSnapshot.id == OrderItem.product_snapshot_id)
        .outerjoin(Shipment, Shipment.id == OrderItem.shipment_id)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.line_number)
    ).all()
    for item, product, shipment in rows:
        last_scan = None
        if shipment is not None:
            last_scan = session.scalar(
                select(ShipmentEvent.occurred_at)
                .where(
                    ShipmentEvent.shipment_id == shipment.id,
                    ShipmentEvent.status.not_in(_NOT_SCANS),
                )
                .order_by(ShipmentEvent.occurred_at.desc())
                .limit(1)
            )
        reported, supported = claims.get(item.id, (None, None))
        lines.append(
            LineFacts(
                line_number=item.line_number,
                name=product.name,
                category=product.category,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
                units_refunded=min(units.get(item.id, 0), item.quantity),
                units_cancelled=item.quantity_cancelled,
                shipment_status=shipment.status if shipment else None,
                dispatched_at=shipment.dispatched_at if shipment else None,
                delivered_at=shipment.delivered_at if shipment else None,
                promised_date=shipment.promised_delivery_date if shipment else None,
                last_scan_at=last_scan,
                supported_quantity=supported,
                claim_reported_at=reported,
            )
        )

    payment = captured_payment(session, order)
    done = committed(requests)
    return OrderFacts(
        order_number=order.order_number,
        placed_at=order.placed_at,
        today=workspace.business_date,
        region=address.region_code,
        tier=account.tier_code,
        shipping_amount=order.shipping_amount,
        amount_paid=payment.amount if payment else ZERO,
        amount_committed=sum((r.approved_amount or Decimal(0) for r in done), ZERO),
        shipping_refunded=_shipping_compensated(session, done),
        lines=tuple(lines),
        investigation_triggers=_investigation_triggers(
            session, account, order, workspace, resolver
        ),
    )
