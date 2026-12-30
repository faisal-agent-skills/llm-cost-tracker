"""Model pricing table and pricing-file overrides.

IMPORTANT: the built-in prices below are *example / placeholder* values in
USD per 1 million tokens. They are NOT guaranteed to be current. Provider
pricing changes frequently, and prices can differ by region, tier, cached
tokens, batch mode, and context length. Always verify prices with the
provider and override them with your own ``--pricing pricing.json`` file
before using the numbers for billing or financial decisions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Mapping, Union

PathLike = Union[str, Path]


@dataclass(frozen=True)
class ModelPricing:
    """Price for one model, in USD per 1 million tokens."""

    model: str
    provider: str
    input_per_1m: Decimal
    output_per_1m: Decimal

    def to_dict(self) -> dict:
        """Return a JSON-serialisable representation (money as strings)."""
        return {
            "model": self.model,
            "provider": self.provider,
            "input_per_1m_usd": str(self.input_per_1m),
            "output_per_1m_usd": str(self.output_per_1m),
        }


# Example prices only -- verify with the provider, override in config.
# USD per 1M input tokens / USD per 1M output tokens.
_EXAMPLE_PRICES: dict[str, tuple[str, str, str]] = {
    # model: (provider, input_per_1m, output_per_1m)
    "gpt-4o": ("OpenAI", "2.50", "10.00"),
    "gpt-4o-mini": ("OpenAI", "0.15", "0.60"),
    "gpt-4.1": ("OpenAI", "2.00", "8.00"),
    "gpt-4.1-mini": ("OpenAI", "0.40", "1.60"),
    "claude-sonnet-4": ("Anthropic", "3.00", "15.00"),
    "claude-opus-4": ("Anthropic", "15.00", "75.00"),
    "claude-3-5-haiku": ("Anthropic", "0.80", "4.00"),
    "gemini-2.5-pro": ("Google", "1.25", "10.00"),
    "gemini-2.5-flash": ("Google", "0.30", "2.50"),
    "gemini-2.0-flash": ("Google", "0.10", "0.40"),
    "deepseek-chat": ("DeepSeek", "0.27", "1.10"),
}

PRICING_DISCLAIMER = (
    "Example prices only -- verify with the provider and override "
    "with --pricing pricing.json. Prices are not guaranteed current."
)


def default_pricing() -> dict[str, ModelPricing]:
    """Return a fresh copy of the built-in example pricing table."""
    return {
        model: ModelPricing(
            model=model,
            provider=provider,
            input_per_1m=Decimal(input_price),
            output_per_1m=Decimal(output_price),
        )
        for model, (provider, input_price, output_price) in _EXAMPLE_PRICES.items()
    }


def _to_decimal(value: object, *, model: str, field: str) -> Decimal:
    """Convert a JSON value to a non-negative Decimal, or raise ValueError."""
    try:
        # str() first so JSON floats like 0.15 do not become binary noise.
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(
            f"pricing for {model!r}: {field} must be a number, got {value!r}"
        ) from exc
    if result < 0:
        raise ValueError(f"pricing for {model!r}: {field} must not be negative")
    return result


def _parse_pricing_entry(model: str, entry: object) -> ModelPricing:
    """Parse one model entry from a pricing override file."""
    if not isinstance(entry, Mapping):
        raise ValueError(
            f"pricing for {model!r} must be an object with "
            "'input_per_1m' and 'output_per_1m'"
        )
    # Accept a few natural spellings for the two price fields.
    input_value = _first_present(
        entry, ("input_per_1m", "input_per_1m_usd", "input", "prompt_per_1m")
    )
    output_value = _first_present(
        entry, ("output_per_1m", "output_per_1m_usd", "output", "completion_per_1m")
    )
    if input_value is None or output_value is None:
        raise ValueError(
            f"pricing for {model!r} must define 'input_per_1m' and 'output_per_1m'"
        )
    provider = entry.get("provider", "custom")
    return ModelPricing(
        model=model,
        provider=str(provider),
        input_per_1m=_to_decimal(input_value, model=model, field="input_per_1m"),
        output_per_1m=_to_decimal(output_value, model=model, field="output_per_1m"),
    )


def _first_present(mapping: Mapping, keys: tuple[str, ...]) -> object | None:
    for key in keys:
        if key in mapping:
            return mapping[key]
    return None


def load_pricing(path: PathLike | None = None) -> dict[str, ModelPricing]:
    """Load pricing, optionally merging overrides from a JSON file.

    The override file may be either a flat mapping of model name to price
    entry, or ``{"models": {...}}``. Entries in the file replace built-in
    entries with the same model name and may add new models; built-in
    models that are not mentioned are kept.

    Example::

        {
          "gpt-4o": {"provider": "OpenAI", "input_per_1m": 2.50,
                     "output_per_1m": 10.00},
          "my-fine-tune": {"input_per_1m": "1.00", "output_per_1m": "2.00"}
        }
    """
    pricing = default_pricing()
    if path is None:
        return pricing

    pricing_path = Path(path)
    try:
        raw_text = pricing_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read pricing file {pricing_path}: {exc}") from exc
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"pricing file {pricing_path} is not valid JSON: {exc}") from exc

    if isinstance(data, Mapping) and isinstance(data.get("models"), Mapping):
        data = data["models"]
    if not isinstance(data, Mapping):
        raise ValueError(
            "pricing file must contain a JSON object mapping model names "
            "to price entries (or an object with a 'models' key)"
        )

    for model, entry in data.items():
        model_name = str(model).strip()
        if not model_name:
            raise ValueError("pricing file contains an empty model name")
        pricing[model_name] = _parse_pricing_entry(model_name, entry)
    return pricing
