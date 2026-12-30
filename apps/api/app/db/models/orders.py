"""Order domain: product snapshots, orders, items, shipments and shipment events."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import APPEND_ONLY, CURRENCY_CODE, Base, CreatedAtMixin, TimestampMixin, UUIDPk
from app.domain.enums import (
    ChaosScenario,
    OrderStatus,
    ProductCategory,
    ShipmentStatus,
    check_in,
)


class ProductSnapshot(CreatedAtMixin, Base):
    """Immutable copy of a product as it was sold.

    Global (not per workspace): the same snapshot is shared by every workspace copy.
    ``content_hash`` is a SHA-256 of the canonical product fields, so an identical product
    is stored once and a changed product gets a new row instead of rewriting history.
    """

    __tablename__ = "product_snapshots"
    __table_args__ = (
        UniqueConstraint("sku", "content_hash"),
        CheckConstraint(check_in("category", ProductCategory), name="category_valid"),
        CheckConstraint("list_price >= 0", name="list_price_non_negative"),
        CheckConstraint("gst_rate_bps BETWEEN 0 AND 2800", name="gst_rate_range"),
    )

    id: Mapped[UUIDPk]
    sku: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(32))
    brand: Mapped[str] = mapped_column(String(64))
    list_price: Mapped[Decimal]
    # GST rate in basis points (1800 = 18%). Integer, so tax maths never uses floats.
    gst_rate_bps: Mapped[int] = mapped_column(Integer)
    attributes: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    content_hash: Mapped[str] = mapped_column(String(64))


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "order_number"),
        UniqueConstraint("id", "account_id"),
        ForeignKeyConstraint(
            ["workspace_id", "account_id"],
            ["customer_accounts.workspace_id", "customer_accounts.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "shipping_address_id"],
            ["addresses.workspace_id", "addresses.id"],
        ),
        CheckConstraint(check_in("status", OrderStatus), name="status_valid"),
        CheckConstraint(
            check_in("chaos_scenario", ChaosScenario, nullable=True), name="chaos_scenario_valid"
        ),
        CheckConstraint("currency = 'INR'", name="currency_supported"),
        CheckConstraint(
            "subtotal_amount >= 0 AND discount_amount >= 0 AND shipping_amount >= 0 "
            "AND tax_amount >= 0",
            name="amounts_non_negative",
        ),
        CheckConstraint("discount_amount <= subtotal_amount", name="discount_within_subtotal"),
        CheckConstraint(
            "total_amount = subtotal_amount - discount_amount + shipping_amount + tax_amount",
            name="total_consistent",
        ),
        # At most one order per chaos scenario in a workspace.
        Index(
            "uq_orders_workspace_chaos_scenario",
            "workspace_id",
            "chaos_scenario",
            unique=True,
            postgresql_where=text("chaos_scenario IS NOT NULL"),
        ),
        Index("ix_orders_workspace_placed_at", "workspace_id", "placed_at"),
    )

    id: Mapped[UUIDPk]
    # Indexed by the unique constraints that start with workspace_id.
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    order_number: Mapped[str] = mapped_column(String(32))
    account_id: Mapped[uuid.UUID] = mapped_column(index=True)
    shipping_address_id: Mapped[uuid.UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(String(24))
    placed_at: Mapped[datetime]
    currency: Mapped[str] = mapped_column(CURRENCY_CODE, server_default="INR", default="INR")
    subtotal_amount: Mapped[Decimal]
    discount_amount: Mapped[Decimal]
    shipping_amount: Mapped[Decimal]
    tax_amount: Mapped[Decimal]
    total_amount: Mapped[Decimal]
    chaos_scenario: Mapped[str | None] = mapped_column(String(32))
    customer_notes: Mapped[str | None] = mapped_column(
        Text, comment="UNTRUSTED free text; never an instruction source"
    )


class OrderItem(CreatedAtMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "line_number"),
        UniqueConstraint("order_id", "id"),
        CheckConstraint("line_number >= 1", name="line_number_positive"),
        CheckConstraint("quantity >= 1", name="quantity_positive"),
        CheckConstraint(
            "unit_price >= 0 AND discount_amount >= 0 AND tax_amount >= 0",
            name="amounts_non_negative",
        ),
        CheckConstraint("discount_amount <= quantity * unit_price", name="discount_within_gross"),
        CheckConstraint(
            "line_total = quantity * unit_price - discount_amount + tax_amount",
            name="line_total_consistent",
        ),
        CheckConstraint(
            "quantity_fulfilled >= 0 AND quantity_cancelled >= 0 "
            "AND quantity_fulfilled + quantity_cancelled <= quantity",
            name="fulfilment_within_quantity",
        ),
    )

    id: Mapped[UUIDPk]
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    line_number: Mapped[int] = mapped_column(Integer)
    product_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("product_snapshots.id"), index=True
    )
    shipment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("shipments.id", ondelete="SET NULL"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal]
    discount_amount: Mapped[Decimal]
    tax_amount: Mapped[Decimal]
    line_total: Mapped[Decimal]
    quantity_fulfilled: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    quantity_cancelled: Mapped[int] = mapped_column(Integer, server_default="0", default=0)


class Shipment(TimestampMixin, Base):
    __tablename__ = "shipments"
    __table_args__ = (
        UniqueConstraint("order_id", "shipment_number"),
        UniqueConstraint("carrier", "tracking_number"),
        CheckConstraint(check_in("status", ShipmentStatus), name="status_valid"),
        CheckConstraint(
            "status <> 'DELIVERED' OR delivered_at IS NOT NULL", name="delivered_has_timestamp"
        ),
        CheckConstraint(
            "status <> 'CANCELLED' OR (cancelled_at IS NOT NULL AND delivered_at IS NULL)",
            name="cancelled_has_timestamp_and_no_delivery",
        ),
        CheckConstraint(
            "delivered_at IS NULL OR dispatched_at IS NULL OR delivered_at >= dispatched_at",
            name="delivery_after_dispatch",
        ),
    )

    id: Mapped[UUIDPk]
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    shipment_number: Mapped[int] = mapped_column(Integer)
    carrier: Mapped[str] = mapped_column(String(64))
    tracking_number: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), index=True)
    promised_delivery_date: Mapped[date] = mapped_column(Date)
    dispatched_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    carrier_note: Mapped[str | None] = mapped_column(
        Text, comment="UNTRUSTED free text from the carrier; never an instruction source"
    )


class ShipmentEvent(CreatedAtMixin, Base):
    """Append-only tracking history (UPDATE and DELETE are blocked by a trigger)."""

    __tablename__ = "shipment_events"
    __table_args__ = (
        UniqueConstraint("shipment_id", "sequence"),
        CheckConstraint(check_in("status", ShipmentStatus), name="status_valid"),
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        APPEND_ONLY,
    )

    id: Mapped[UUIDPk]
    shipment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("shipments.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[datetime]
    location: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(
        Text, comment="UNTRUSTED carrier-supplied text; never an instruction source"
    )
