"""What a turn's tokens cost, at published on-demand prices.

Source: https://console.groq.com/docs/models, read on 31 December 2026. Prices change, and
a free-tier key is not billed at all, so this is a list-price estimate.
"""

from __future__ import annotations

from decimal import Decimal

PRICE_SOURCE = "https://console.groq.com/docs/models"
PRICES_AS_OF = "2026-12-31"

# USD per million tokens: (input, output).
PRICES = {
    "openai/gpt-oss-120b": (Decimal("0.33"), Decimal("0.71")),
    "openai/gpt-oss-20b": (Decimal("0.17"), Decimal("0.36")),
}


def cost_usd(model: str | None, prompt_tokens: int, completion_tokens: int) -> Decimal | None:
    """``None`` when tokens were used by a model with no listed price."""
    if not prompt_tokens and not completion_tokens:
        return Decimal(0)  # no model was called
    if model not in PRICES:
        return None
    input_price, output_price = PRICES[model]
    return (prompt_tokens * input_price + completion_tokens * output_price) / Decimal(1_000_000)
