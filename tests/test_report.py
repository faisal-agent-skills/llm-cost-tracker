"""Tests for CSV parsing and report aggregation."""

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from llm_cost_tracker.pricing import ModelPricing
from llm_cost_tracker.report import parse_usage_csv, report_from_csv

PRICING = {
    "gpt-4o": ModelPricing("gpt-4o", "OpenAI", Decimal("2.50"), Decimal("10.00")),
    "gpt-4o-mini": ModelPricing(
        "gpt-4o-mini", "OpenAI", Decimal("0.15"), Decimal("0.60")
    ),
}

SAMPLE_CSV = """date,model,input_tokens,output_tokens,feature,user
2026-01-01,gpt-4o,1000000,500000,chat,alice
2026-01-01,gpt-4o-mini,1000000,1000000,chat,bob
2026-01-02,gpt-4o,200000,100000,summarize,alice
2026-01-02,mystery-model,999999,999999,chat,alice
not-a-date,gpt-4o,100,100,chat,alice
"""


class ReportTests(unittest.TestCase):
    def _write_csv(self, text: str) -> str:
        handle = tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8"
        )
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return handle.name

    def test_aggregation_by_model_day_feature(self):
        report = report_from_csv(self._write_csv(SAMPLE_CSV), PRICING)
        # gpt-4o: (2.50 + 5.00) + (0.50 + 1.00) = 9.00
        # gpt-4o-mini: 0.15 + 0.60 = 0.75  -> total 9.75
        self.assertEqual(report.total_cost, Decimal("9.75"))
        self.assertEqual(report.by_model["gpt-4o"].cost, Decimal("9.00"))
        self.assertEqual(report.by_model["gpt-4o"].requests, 2)
        self.assertEqual(report.by_day["2026-01-01"].cost, Decimal("8.25"))
        self.assertEqual(report.by_day["2026-01-02"].cost, Decimal("1.50"))
        self.assertEqual(report.by_feature["chat"].cost, Decimal("8.25"))
        self.assertEqual(report.by_feature["summarize"].cost, Decimal("1.50"))
        self.assertEqual(report.by_user["alice"].requests, 2)

    def test_unknown_model_reported_separately_not_crashed(self):
        report = report_from_csv(self._write_csv(SAMPLE_CSV), PRICING)
        self.assertIn("mystery-model", report.unknown_models)
        self.assertEqual(report.unknown_requests, 1)
        self.assertEqual(
            report.unknown_models["mystery-model"].input_tokens, 999999
        )
        # Unknown model must not appear in priced totals.
        self.assertNotIn("mystery-model", report.by_model)

    def test_malformed_row_skipped_and_counted(self):
        rows, skipped = parse_usage_csv(self._write_csv(SAMPLE_CSV))
        self.assertEqual(len(rows), 4)
        self.assertEqual(skipped, 1)

    def test_top_cost_drivers_ranked(self):
        report = report_from_csv(self._write_csv(SAMPLE_CSV), PRICING)
        drivers = report.top_cost_drivers(limit=1)
        self.assertEqual([d.name for d in drivers], ["gpt-4o"])

    def test_missing_required_column_is_error(self):
        path = self._write_csv("date,model,input_tokens\n2026-01-01,gpt-4o,10\n")
        with self.assertRaises(ValueError):
            parse_usage_csv(path)

    def test_optional_feature_column_absent(self):
        csv_text = (
            "date,model,input_tokens,output_tokens\n"
            "2026-01-01,gpt-4o,1000000,0\n"
        )
        report = report_from_csv(self._write_csv(csv_text), PRICING)
        self.assertEqual(report.total_cost, Decimal("2.50"))
        self.assertIn("(unspecified)", report.by_feature)

    def test_report_to_dict_is_json_ready(self):
        import json

        report = report_from_csv(self._write_csv(SAMPLE_CSV), PRICING)
        payload = json.loads(json.dumps(report.to_dict()))
        self.assertEqual(payload["total_cost_usd"], "9.750000")
        self.assertEqual(payload["unknown_requests"], 1)
        self.assertEqual(payload["by_model"][0]["name"], "gpt-4o")


if __name__ == "__main__":
    unittest.main()
