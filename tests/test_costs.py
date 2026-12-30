"""Tests for cost math, pricing overrides, and model comparison."""

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from llm_cost_tracker.costs import (
    calculate_cost,
    compare_models,
    estimate_tokens_from_text,
)
from llm_cost_tracker.pricing import ModelPricing, default_pricing, load_pricing


class CostMathTests(unittest.TestCase):
    def setUp(self):
        self.pricing = ModelPricing(
            model="test-model",
            provider="Test",
            input_per_1m=Decimal("2.50"),
            output_per_1m=Decimal("10.00"),
        )

    def test_cost_math(self):
        # 1M input @ $2.50 + 500k output @ $10.00 = $2.50 + $5.00
        breakdown = calculate_cost(self.pricing, 1_000_000, 500_000)
        self.assertEqual(breakdown.input_cost, Decimal("2.50"))
        self.assertEqual(breakdown.output_cost, Decimal("5.00"))
        self.assertEqual(breakdown.total_cost, Decimal("7.50"))

    def test_small_token_counts_use_decimal_precision(self):
        # 1,000 input tokens @ $2.50/1M = $0.0025 exactly.
        breakdown = calculate_cost(self.pricing, 1_000, 0)
        self.assertEqual(breakdown.total_cost, Decimal("0.0025"))

    def test_zero_tokens_cost_zero(self):
        breakdown = calculate_cost(self.pricing, 0, 0)
        self.assertEqual(breakdown.total_cost, Decimal("0"))

    def test_negative_tokens_rejected(self):
        with self.assertRaises(ValueError):
            calculate_cost(self.pricing, -1, 0)
        with self.assertRaises(ValueError):
            calculate_cost(self.pricing, 0, -5)

    def test_estimate_tokens_from_text(self):
        self.assertEqual(estimate_tokens_from_text(""), 0)
        self.assertEqual(estimate_tokens_from_text("abcd"), 1)
        self.assertEqual(estimate_tokens_from_text("a" * 41), 11)  # ceil(41/4)


class PricingOverrideTests(unittest.TestCase):
    def _write_pricing(self, data) -> str:
        handle = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        json.dump(data, handle)
        handle.close()
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return handle.name

    def test_default_table_has_common_providers(self):
        table = default_pricing()
        for model in ("gpt-4o", "claude-sonnet-4", "gemini-2.5-flash"):
            self.assertIn(model, table)

    def test_override_replaces_and_adds_models(self):
        path = self._write_pricing(
            {
                "gpt-4o": {"input_per_1m": 1.00, "output_per_1m": "2.00"},
                "my-model": {
                    "provider": "Custom",
                    "input_per_1m": "0.50",
                    "output_per_1m": "1.50",
                },
            }
        )
        table = load_pricing(path)
        self.assertEqual(table["gpt-4o"].input_per_1m, Decimal("1.00"))
        self.assertEqual(table["gpt-4o"].output_per_1m, Decimal("2.00"))
        self.assertEqual(table["my-model"].provider, "Custom")
        # Untouched built-in models are kept.
        self.assertIn("claude-sonnet-4", table)

    def test_override_with_models_wrapper(self):
        path = self._write_pricing(
            {"models": {"x": {"input_per_1m": 1, "output_per_1m": 2}}}
        )
        self.assertIn("x", load_pricing(path))

    def test_invalid_pricing_file_rejected(self):
        path = self._write_pricing({"bad": {"input_per_1m": 1}})  # no output price
        with self.assertRaises(ValueError):
            load_pricing(path)

    def test_negative_price_rejected(self):
        path = self._write_pricing(
            {"bad": {"input_per_1m": -1, "output_per_1m": 2}}
        )
        with self.assertRaises(ValueError):
            load_pricing(path)

    def test_missing_pricing_file_rejected(self):
        with self.assertRaises(ValueError):
            load_pricing("/nonexistent/pricing.json")


class CompareTests(unittest.TestCase):
    def test_compare_sorted_cheapest_first(self):
        table = {
            "expensive": ModelPricing("expensive", "T", Decimal("10"), Decimal("30")),
            "cheap": ModelPricing("cheap", "T", Decimal("0.10"), Decimal("0.40")),
            "mid": ModelPricing("mid", "T", Decimal("2.50"), Decimal("10")),
        }
        ranked = compare_models(table, 1_000_000, 1_000_000)
        self.assertEqual(
            [b.model for b in ranked], ["cheap", "mid", "expensive"]
        )
        costs = [b.total_cost for b in ranked]
        self.assertEqual(costs, sorted(costs))


if __name__ == "__main__":
    unittest.main()
