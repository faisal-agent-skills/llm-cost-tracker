"""CLI smoke tests: every subcommand, JSON output, and exit codes."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from llm_cost_tracker.cli import main

USAGE_CSV = """date,model,input_tokens,output_tokens,feature
2026-01-01,gpt-4o,1000000,500000,chat
2026-01-02,gpt-4o-mini,1000000,1000000,chat
2026-01-02,unknown-model,1000,1000,chat
"""


def run_cli(argv):
    """Run the CLI capturing stdout/stderr; return (exit_code, out, err)."""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, encoding="utf-8"
        )
        handle.write(USAGE_CSV)
        handle.close()
        self.usage_csv = handle.name
        self.addCleanup(Path(self.usage_csv).unlink, missing_ok=True)

    def test_estimate(self):
        code, out, _ = run_cli(
            ["estimate", "--model", "gpt-4o",
             "--input-tokens", "1000000", "--output-tokens", "500000"]
        )
        self.assertEqual(code, 0)
        self.assertIn("Total cost:", out)
        self.assertIn("$7.500000", out)  # 2.50 + 5.00 at example prices

    def test_estimate_unknown_model_errors(self):
        code, _out, err = run_cli(["estimate", "--model", "no-such-model"])
        self.assertEqual(code, 2)
        self.assertIn("unknown model", err)

    def test_estimate_with_text_file(self):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as handle:
            handle.write("a" * 400)  # ~100 tokens by chars/4
            text_path = handle.name
        self.addCleanup(Path(text_path).unlink, missing_ok=True)
        code, out, _ = run_cli(
            ["estimate", "--model", "gpt-4o", "--text", text_path]
        )
        self.assertEqual(code, 0)
        self.assertIn("approximate", out)
        self.assertIn("100", out)

    def test_report_text_and_json(self):
        code, out, _ = run_cli(["report", self.usage_csv])
        self.assertEqual(code, 0)
        self.assertIn("By model:", out)
        self.assertIn("Unknown models", out)

        code, out, _ = run_cli(["report", self.usage_csv, "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["total_requests"], 3)
        self.assertEqual(payload["unknown_requests"], 1)

    def test_budget_ok_exit_zero(self):
        code, out, _ = run_cli(
            ["budget", self.usage_csv, "--monthly-limit", "10000"]
        )
        self.assertEqual(code, 0)
        self.assertIn("Alert level:", out)

    def test_budget_over_limit_exit_nonzero(self):
        # Spend is $7.50 + $0.75 = $8.25 at example prices; limit $1 is over.
        code, out, _ = run_cli(
            ["budget", self.usage_csv, "--monthly-limit", "1"]
        )
        self.assertNotEqual(code, 0)
        self.assertIn("OVER BUDGET", out)

    def test_compare_sorted_cheapest_first(self):
        code, out, _ = run_cli(
            ["compare", "--input-tokens", "1000000",
             "--output-tokens", "1000000", "--json"]
        )
        self.assertEqual(code, 0)
        models = json.loads(out)["models"]
        totals = [float(m["total_cost_usd"]) for m in models]
        self.assertEqual(totals, sorted(totals))
        self.assertGreater(len(models), 5)

    def test_models_command(self):
        code, out, _ = run_cli(["models"])
        self.assertEqual(code, 0)
        self.assertIn("gpt-4o", out)
        self.assertIn("Example prices", out)

    def test_pricing_override_via_cli_both_positions(self):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as handle:
            json.dump(
                {"gpt-4o": {"input_per_1m": 1, "output_per_1m": 1}}, handle
            )
            pricing_path = handle.name
        self.addCleanup(Path(pricing_path).unlink, missing_ok=True)

        for argv in (
            ["--pricing", pricing_path, "estimate", "--model", "gpt-4o",
             "--input-tokens", "1000000"],
            ["estimate", "--model", "gpt-4o", "--input-tokens", "1000000",
             "--pricing", pricing_path],
        ):
            code, out, _ = run_cli(argv)
            self.assertEqual(code, 0)
            self.assertIn("$1.000000", out)


if __name__ == "__main__":
    unittest.main()
