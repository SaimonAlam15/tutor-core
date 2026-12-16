"""Model prices and what a call costs. Prices are US dollars per 1M tokens, standard tier.

Check https://openai.com/api/pricing before relying on these, and override them per deployment
with the MODEL_PRICES setting (app/core/config.py) rather than editing this file.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel

from .providers.base import Usage


class ModelPrice(BaseModel):
    input: Decimal  # per 1M prompt tokens
    output: Decimal  # per 1M output tokens (reasoning tokens bill as output)
    cached_input: Decimal | None = None  # per 1M cached prompt tokens; None = same as input


# OpenAI standard (non-batch) rates, checked 2026-12-16. Batch/Flex is half of these.
DEFAULT_PRICES: dict[str, ModelPrice] = {
    "gpt-6.1-terra": ModelPrice(input="1.00", cached_input="0.05", output="5.00"),
    "gpt-6.2-sol": ModelPrice(input="2.00", cached_input="0.10", output="10.00"),
}

MILLION = Decimal(1_000_000)


def find_price(model: str | None, prices: dict[str, ModelPrice]) -> ModelPrice | None:
    """Exact name first, then the longest known name the model starts with, so a dated
    snapshot like "gpt-6.1-terra-2026-10-26" still gets gpt-6.1-terra's price."""
    if not model:
        return None
    if model in prices:
        return prices[model]
    matches = [name for name in prices if model.startswith(name)]
    return prices[max(matches, key=len)] if matches else None


def call_cost(usage: Usage, price: ModelPrice | None) -> Decimal | None:
    """Dollars for one call, or None if the model has no price."""
    if price is None:
        return None
    cached = min(usage.cached_input_tokens, usage.input_tokens)
    cached_rate = price.input if price.cached_input is None else price.cached_input
    dollars = (
        (usage.input_tokens - cached) * price.input
        + cached * cached_rate
        + usage.output_tokens * price.output
    ) / MILLION
    return dollars.quantize(Decimal("0.00000001"))
