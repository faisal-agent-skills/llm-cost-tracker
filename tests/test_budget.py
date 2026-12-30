"""Tests for budget projection, alert levels, and exit codes."""

import unittest
from datetime import date
from decimal import Decimal

from llm_cost_tracker.budget import alert_level_for, check_budget
from llm_cost_tracker.pricing import ModelPricing
from llm_cost_tracker.report import UsageRow

# $10 per 1M input tokens, free output: 1M input tokens = $10 exactly.
PRICING = {
    "model-a": ModelPricing("model-a", "Test", Decimal("10"), Decimal("0")),
}


def row(day: int, input_tokens: int, month: int = 1, model: str = "model-a"):
    return UsageRow(
        date=date(2026, month, day),
        model=model,
        input_tokens=input_tokens,
        output_tokens=0,
    )


class BudgetTests(unittest.TestCase):
    def test_projection_from_daily_average(self):
        # Jan 1-2: $10/day. January has 31 days -> projected $310.
        rows = [row(1, 1_000_000), row(2, 1_000_000)]
        result = check_budget(rows, PRICING, Decimal("1000"))
        self.assertEqual(result.month, "2026-01")
        self.assertEqual(result.month_spend, Decimal("20"))
        self.assertEqual(result.daily_average, Decimal("10"))
        self.assertEqual(result.projected_month_end, Decimal("310"))
        self.assertEqual(result.percent_used, Decimal("2"))
        self.assertEqual(result.alert_level, "ok")
        self.assertFalse(result.over_budget)

    def test_only_latest_month_counts(self):
        rows = [row(15, 5_000_000, month=12), row(1, 1_000_000, month=1)]
        # Latest month is January 2026 (rows above use year 2026 for both,
        # so December is later). Use explicit dates instead:
        rows = [
            UsageRow(date(2025, 12, 15), "model-a", 5_000_000, 0),
            UsageRow(date(2026, 1, 1), "model-a", 1_000_000, 0),
        ]
        result = check_budget(rows, PRICING, Decimal("1000"))
        self.assertEqual(result.month, "2026-01")
        self.assertEqual(result.month_spend, Decimal("10"))

    def test_warning_when_projected_above_80_percent(self):
        # $10 on one observed day in January -> projected $310.
        # Limit $350: projected is ~88.6% -> warning, not over budget.
        result = check_budget([row(1, 1_000_000)], PRICING, Decimal("350"))
        self.assertEqual(result.alert_level, "warning")
        self.assertFalse(result.over_budget)
        self.assertFalse(result.projected_over_budget)

    def test_critical_and_over_budget(self):
        # $20 spent against a $15 limit: over budget, critical.
        rows = [row(1, 1_000_000), row(2, 1_000_000)]
        result = check_budget(rows, PRICING, Decimal("15"))
        self.assertTrue(result.over_budget)
        self.assertTrue(result.projected_over_budget)
        self.assertEqual(result.alert_level, "critical")
        self.assertGreater(result.percent_used, Decimal("100"))

    def test_alert_level_thresholds(self):
        self.assertEqual(alert_level_for(Decimal("10"), Decimal("10")), "ok")
        self.assertEqual(alert_level_for(Decimal("80"), Decimal("10")), "warning")
        self.assertEqual(alert_level_for(Decimal("10"), Decimal("99")), "warning")
        self.assertEqual(alert_level_for(Decimal("100"), Decimal("10")), "critical")
        self.assertEqual(alert_level_for(Decimal("10"), Decimal("150")), "critical")

    def test_unknown_models_excluded_but_counted(self):
        rows = [row(1, 1_000_000), row(1, 5_000_000, model="unknown-x")]
        result = check_budget(rows, PRICING, Decimal("1000"))
        self.assertEqual(result.month_spend, Decimal("10"))
        self.assertEqual(result.unknown_requests, 1)

    def test_empty_rows(self):
        result = check_budget([], PRICING, Decimal("100"))
        self.assertEqual(result.month_spend, Decimal("0"))
        self.assertEqual(result.alert_level, "ok")
        self.assertFalse(result.over_budget)

    def test_non_positive_limit_rejected(self):
        with self.assertRaises(ValueError):
            check_budget([row(1, 100)], PRICING, Decimal("0"))


if __name__ == "__main__":
    unittest.main()
