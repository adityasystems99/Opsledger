"""Exact money arithmetic (POL-07). Decimal only; never float."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

PAISA = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Decimal | int | str) -> Decimal:
    """Round to the nearest paisa, halves up (POL-07-1.4)."""
    if isinstance(value, float):
        raise TypeError("money must never be built from a float")
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


def share_of_line(line_total: Decimal, quantity: int, already: int, units: int) -> Decimal:
    """What ``units`` of a line cost after ``already`` units were refunded. Rounding the
    running total means the refunds of one line never add up to more than was paid."""
    if units < 0 or already < 0 or already + units > quantity:
        raise ValueError("units out of range")
    return money(line_total * (already + units) / quantity) - money(line_total * already / quantity)
