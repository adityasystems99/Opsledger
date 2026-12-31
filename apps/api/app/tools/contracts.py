"""Typed inputs and outputs of the three tools.

Inputs reject unknown fields, so there is no way to pass an amount, a customer, an approval
or a policy: a model can only say which order, which lines, and why.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import RefundMethod, RefundReason
from app.rules.model import Decision

OrderNumber = Annotated[str, Field(pattern=r"^ORD-[A-Z0-9-]{1,24}$")]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Output(BaseModel):
    model_config = ConfigDict(frozen=True)


class LookupOrderInput(_Input):
    order_number: OrderNumber


class ItemView(_Output):
    line_number: int
    sku: str
    name: str
    category: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    refunded_quantity: int
    cancelled_quantity: int
    shipment_status: str | None
    promised_delivery_date: date | None
    delivered_at: datetime | None


class RefundView(_Output):
    number: str
    reason: str
    status: str
    amount: Decimal | None


class OrderView(_Output):
    order_number: str
    status: str
    placed_at: datetime
    business_date: date
    total_amount: Decimal
    shipping_amount: Decimal
    payment_method: str | None
    amount_paid: Decimal
    amount_refunded: Decimal
    items: tuple[ItemView, ...]
    refunds: tuple[RefundView, ...]


class LookupOrderResult(_Output):
    found: bool
    order: OrderView | None = None


class ItemClaim(_Input):
    line_number: int = Field(ge=1, le=100)
    quantity: int = Field(ge=1, le=1000)


class CheckEligibilityInput(_Input):
    order_number: OrderNumber
    reason: RefundReason
    items: tuple[ItemClaim, ...] = Field(default=(), max_length=50)  # empty: the whole order
    refund_method: RefundMethod = RefundMethod.ORIGINAL_METHOD
    opened: bool | None = None
    seal_intact: bool | None = None


class QuoteLineView(_Output):
    line_number: int
    name: str
    quantity: int
    amount: Decimal
    held_quantity: int


class CheckEligibilityResult(_Output):
    found: bool
    decision: Decision | None = None
    quote_id: uuid.UUID | None = None
    amount: Decimal = Decimal("0.00")
    currency: str = "INR"
    lines: tuple[QuoteLineView, ...] = ()
    shipping_refund: Decimal = Decimal("0.00")
    pickup_fee: Decimal = Decimal("0.00")
    restocking_fee: Decimal = Decimal("0.00")
    reasons: tuple[str, ...] = ()
    citations: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    expires_at: datetime | None = None


class ExecuteRefundInput(_Input):
    quote_id: uuid.UUID


class ExecutionStatus(StrEnum):
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    COMPLETED = "COMPLETED"
    PENDING_RECONCILIATION = "PENDING_RECONCILIATION"
    ESCALATED = "ESCALATED"
    REJECTED = "REJECTED"


class ExecuteRefundResult(_Output):
    status: ExecutionStatus
    reason: str | None = None
    transaction_id: uuid.UUID | None = None
    amount: Decimal | None = None
