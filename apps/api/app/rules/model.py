"""Inputs and outputs of the rules engine.

Nothing here is an amount supplied by a customer or a model: a ``Claim`` says what is being
claimed, and every rupee in a ``Quote`` is computed from ``OrderFacts``. Risk signals only
appear as ``investigation_triggers``, which can pause a case but never change an amount
(POL-03-1.1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from app.domain.enums import RefundMethod, RefundReason
from app.domain.money import ZERO


class Decision(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    PARTIAL = "PARTIAL"
    INELIGIBLE = "INELIGIBLE"
    NEEDS_INFO = "NEEDS_INFO"  # ask the customer
    NEEDS_EVIDENCE = "NEEDS_EVIDENCE"  # ask for evidence; never a rejection
    NEEDS_REVIEW = "NEEDS_REVIEW"  # a person decides; no quote


QUOTABLE = frozenset({Decision.ELIGIBLE, Decision.PARTIAL})


@dataclass(frozen=True)
class LineFacts:
    line_number: int
    name: str
    category: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal  # paid for the line, discount share and GST included
    units_refunded: int = 0  # already refunded or committed
    units_cancelled: int = 0
    shipment_status: str | None = None
    dispatched_at: datetime | None = None
    delivered_at: datetime | None = None
    promised_date: date | None = None
    last_scan_at: datetime | None = None
    supported_quantity: int | None = None  # from a claim assessment, if any
    claim_reported_at: datetime | None = None


@dataclass(frozen=True)
class OrderFacts:
    order_number: str
    placed_at: datetime
    today: date  # the workspace's business date
    region: str
    tier: str
    shipping_amount: Decimal
    amount_paid: Decimal  # captured payment; zero if nothing was collected
    amount_committed: Decimal  # already refunded or approved
    shipping_refunded: bool
    lines: tuple[LineFacts, ...]
    investigation_triggers: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClaimLine:
    line_number: int
    quantity: int


@dataclass(frozen=True)
class Claim:
    reason: RefundReason
    lines: tuple[ClaimLine, ...] = ()  # empty means every line
    refund_method: RefundMethod = RefundMethod.ORIGINAL_METHOD
    opened: bool | None = None  # electronics returns (POL-07-2.3)
    seal_intact: bool | None = None  # personal care returns (POL-01-2.4)


@dataclass(frozen=True)
class QuoteLine:
    line_number: int
    name: str
    quantity: int
    amount: Decimal  # before fees
    held_quantity: int = 0


@dataclass(frozen=True)
class Quote:
    decision: Decision
    reasons: tuple[str, ...]
    citations: tuple[str, ...]
    governing_date: date
    amount: Decimal = ZERO
    lines: tuple[QuoteLine, ...] = ()
    shipping_refund: Decimal = ZERO
    pickup_fee: Decimal = ZERO
    restocking_fee: Decimal = ZERO
    conditions: tuple[str, ...] = ()  # what the reviewer must check
    missing: tuple[str, ...] = ()  # fields to ask the customer for
    requires_cancellation: bool = False
