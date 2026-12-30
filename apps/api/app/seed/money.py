"""Exact money arithmetic for the seed, following POL-07. Decimal only; never float."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Decimal | int | str) -> Decimal:
    """Round to the nearest paisa, halves up (POL-07-1.4)."""
    if isinstance(value, float):
        raise TypeError("money must never be built from a float")
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineAmounts:
    quantity: int
    unit_price: Decimal
    gross: Decimal
    discount: Decimal
    tax: Decimal
    total: Decimal


def price_lines(
    lines: list[tuple[Decimal, int, int]], order_discount: Decimal
) -> list[LineAmounts]:
    """Price (unit price, quantity, GST basis points) lines.

    The order discount is shared in proportion to gross value (POL-07-1.2); the last line
    takes the rounding remainder so the shares add up to the discount exactly. GST is charged
    on each line's value after its discount share (POL-07-1.3).
    """
    gross = [money(price * qty) for price, qty, _ in lines]
    subtotal = sum(gross, ZERO)
    if order_discount < 0 or order_discount > subtotal:
        raise ValueError("discount must be between 0 and the subtotal")
    shares: list[Decimal] = []
    for i, g in enumerate(gross):
        if i == len(gross) - 1:
            shares.append(order_discount - sum(shares, ZERO))
        else:
            shares.append(money(order_discount * g / subtotal) if subtotal else ZERO)
    result = []
    for (price, qty, bps), g, share in zip(lines, gross, shares, strict=True):
        tax = money((g - share) * bps / Decimal(10000))
        result.append(LineAmounts(qty, money(price), g, share, tax, g - share + tax))
    return result


def refund_for_units(line: LineAmounts, units: int) -> Decimal:
    """What the customer paid for ``units`` of a line, including its tax and discount share."""
    if not 0 <= units <= line.quantity:
        raise ValueError("units out of range")
    if units == line.quantity:
        return line.total
    return money(line.total * units / line.quantity)
