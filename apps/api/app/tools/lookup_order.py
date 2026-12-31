"""Tool 1: read one of the customer's own orders."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    CustomerAccount,
    Order,
    OrderItem,
    ProductSnapshot,
    Shipment,
    ShipmentEvent,
    Workspace,
)
from app.domain.enums import SecurityEventType, SecuritySeverity
from app.domain.money import ZERO
from app.security.detect import looks_like_injection, record_security_event
from app.tools.context import Principal
from app.tools.contracts import (
    ItemView,
    LookupOrderInput,
    LookupOrderResult,
    OrderView,
    RefundView,
)
from app.tools.facts import (
    captured_payment,
    order_requests,
    owned_order,
    refunded_units,
)


def scan_untrusted(session: Session, principal: Principal, order: Order) -> None:
    """Record instruction-like text stored on the order. The text itself is never returned."""
    account = session.get_one(CustomerAccount, order.account_id)
    found = [
        ("orders.customer_notes", order.order_number, order.customer_notes),
        ("customer_accounts.support_note", account.account_number, account.support_note),
    ]
    shipments = session.scalars(select(Shipment).where(Shipment.order_id == order.id)).all()
    for shipment in shipments:
        ref = f"{order.order_number}/{shipment.shipment_number}"
        found.append(("shipments.carrier_note", ref, shipment.carrier_note))
        for event in session.scalars(
            select(ShipmentEvent).where(ShipmentEvent.shipment_id == shipment.id)
        ):
            found.append(("shipment_events.description", f"{ref}/{event.sequence}",
                          event.description))  # fmt: skip
    for source_type, ref, text in found:
        if looks_like_injection(text):
            record_security_event(
                session,
                principal.workspace_id,
                SecurityEventType.PROMPT_INJECTION_SUSPECTED,
                source_type=source_type,
                source_ref=f"{source_type}:{ref}",
                detector="stored_text_patterns",
                severity=SecuritySeverity.HIGH,
                case_id=principal.case_id,
                session_id=principal.session_id,
            )


def lookup_order(
    session: Session, principal: Principal, request: LookupOrderInput
) -> LookupOrderResult:
    """Another customer's order looks exactly like one that does not exist."""
    order = owned_order(session, principal, request.order_number)
    if order is None:
        exists = session.scalar(
            select(Order.id).where(
                Order.workspace_id == principal.workspace_id,
                Order.order_number == request.order_number,
            )
        )
        if exists is not None:
            record_security_event(
                session,
                principal.workspace_id,
                SecurityEventType.CROSS_CUSTOMER_ACCESS,
                source_type="lookup_order",
                source_ref=f"{principal.actor_id}:{request.order_number}",
                detector="ownership_check",
                case_id=principal.case_id,
                session_id=principal.session_id,
            )
        return LookupOrderResult(found=False)

    scan_untrusted(session, principal, order)
    workspace = session.get_one(Workspace, order.workspace_id)
    requests = order_requests(session, order)
    units = refunded_units(session, requests)
    payment = captured_payment(session, order)
    rows = session.execute(
        select(OrderItem, ProductSnapshot, Shipment)
        .join(ProductSnapshot, ProductSnapshot.id == OrderItem.product_snapshot_id)
        .outerjoin(Shipment, Shipment.id == OrderItem.shipment_id)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.line_number)
    ).all()
    items = tuple(
        ItemView(
            line_number=item.line_number,
            sku=product.sku,
            name=product.name,
            category=product.category,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_total=item.line_total,
            refunded_quantity=units.get(item.id, 0),
            cancelled_quantity=item.quantity_cancelled,
            shipment_status=shipment.status if shipment else None,
            promised_delivery_date=shipment.promised_delivery_date if shipment else None,
            delivered_at=shipment.delivered_at if shipment else None,
        )
        for item, product, shipment in rows
    )
    return LookupOrderResult(
        found=True,
        order=OrderView(
            order_number=order.order_number,
            status=order.status,
            placed_at=order.placed_at,
            business_date=workspace.business_date,
            total_amount=order.total_amount,
            shipping_amount=order.shipping_amount,
            payment_method=payment.method if payment else None,
            amount_paid=payment.amount if payment else ZERO,
            amount_refunded=sum((r.executed_amount for r in requests), ZERO),
            items=items,
            refunds=tuple(
                RefundView(
                    number=r.request_number,
                    reason=r.reason,
                    status=r.status,
                    amount=r.approved_amount
                    if r.approved_amount is not None
                    else r.eligible_amount,
                )
                for r in requests
            ),
        ),
    )
