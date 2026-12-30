"""Core cost arithmetic. All money math uses :class:`decimal.Decimal`."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from .pricing import ModelPricing

TOKENS_PER_PRICE_UNIT = Decimal(1_000_000)


@dataclass(frozen=True)
class CostBreakdown:
    """Input, output, and total cost for one model workload."""

    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    input_cost: Decimal
    output_cost: Decimal

    @property
    def total_cost(self) -> Decimal:
        """Total cost in USD."""
        return self.input_cost + self.output_cost

    def to_dict(self) -> dict:
        """Return a JSON-serialisable representation (money as strings)."""
        return {
            "model": self.model,
            "provider": self.provider,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "input_cost_usd": format_money(self.input_cost),
            "output_cost_usd": format_money(self.output_cost),
            "total_cost_usd": format_money(self.total_cost),
        }


def _validate_token_count(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if value < 0:
        raise ValueError(f"{name} must not be negative, got {value}")
    return value


def calculate_cost(
    pricing: ModelPricing, input_tokens: int, output_tokens: int
) -> CostBreakdown:
    """Calculate the cost of a workload under one model's pricing.

    Cost = tokens / 1,000,000 * price-per-1M, computed separately for
    input and output tokens with exact Decimal arithmetic.
    """
    input_tokens = _validate_token_count(input_tokens, "input_tokens")
    output_tokens = _validate_token_count(output_tokens, "output_tokens")
    input_cost = (
        Decimal(input_tokens) / TOKENS_PER_PRICE_UNIT * pricing.input_per_1m
    )
    output_cost = (
        Decimal(output_tokens) / TOKENS_PER_PRICE_UNIT * pricing.output_per_1m
    )
    return CostBreakdown(
        model=pricing.model,
        provider=pricing.provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        input_cost=input_cost,
        output_cost=output_cost,
    )


def compare_models(
    pricing_table: dict[str, ModelPricing],
    input_tokens: int,
    output_tokens: int,
) -> list[CostBreakdown]:
    """Cost the same workload on every model, cheapest first.

    Ties are broken by model name so the ordering is deterministic.
    """
    breakdowns = [
        calculate_cost(pricing, input_tokens, output_tokens)
        for pricing in pricing_table.values()
    ]
    return sorted(breakdowns, key=lambda b: (b.total_cost, b.model))


def estimate_tokens_from_text(text: str) -> int:
    """Roughly estimate token count from text (chars / 4 heuristic).

    This is an approximation only -- real tokenisers vary by model and
    language. It is useful for a quick sanity check, not for billing.
    """
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def format_money(value: Decimal) -> str:
    """Format a Decimal amount as a plain 6-decimal-place string."""
    return f"{value:.6f}"


def format_usd(value: Decimal) -> str:
    """Format a Decimal amount as ``$x.xxxxxx`` for display."""
    return f"${format_money(value)}"
