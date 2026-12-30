"""Command-line interface: ``python -m llm_cost_tracker <subcommand>``.

Subcommands: ``estimate``, ``report``, ``budget``, ``compare``, ``models``.
Every subcommand accepts ``--pricing pricing.json`` to override the
built-in example prices.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .budget import check_budget
from .costs import (
    calculate_cost,
    compare_models,
    estimate_tokens_from_text,
    format_usd,
)
from .pricing import PRICING_DISCLAIMER, load_pricing
from .report import GroupTotals, UsageReport, parse_usage_csv, report_from_csv

EXIT_OK = 0
EXIT_OVER_BUDGET = 1
EXIT_ERROR = 2


def _decimal_arg(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError(f"invalid number: {value!r}") from exc


def _non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer: {value!r}") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for all subcommands."""
    parser = argparse.ArgumentParser(
        prog="llm-cost-tracker",
        description=(
            "Calculate and track OpenAI / Claude / Gemini API token costs "
            "from usage logs, with budget alerts. " + PRICING_DISCLAIMER
        ),
    )
    parser.add_argument(
        "--pricing",
        metavar="FILE",
        default=None,
        help="JSON file overriding the built-in example prices",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_pricing(sub: argparse.ArgumentParser) -> None:
        # SUPPRESS default so a global --pricing given before the
        # subcommand is not overwritten by the subcommand's default.
        sub.add_argument(
            "--pricing",
            metavar="FILE",
            default=argparse.SUPPRESS,
            help="JSON file overriding the built-in example prices",
        )

    estimate = subparsers.add_parser(
        "estimate", help="estimate the cost of one workload on one model"
    )
    estimate.add_argument("--model", required=True, help="model name, e.g. gpt-4o")
    estimate.add_argument("--input-tokens", type=_non_negative_int, default=0)
    estimate.add_argument("--output-tokens", type=_non_negative_int, default=0)
    estimate.add_argument(
        "--text",
        metavar="FILE",
        default=None,
        help="estimate input tokens from a text file (chars/4, approximate)",
    )
    estimate.add_argument("--json", action="store_true", help="output JSON")
    add_pricing(estimate)

    report = subparsers.add_parser(
        "report", help="aggregate a usage CSV by model, day, and feature"
    )
    report.add_argument("usage_csv", help="CSV: date,model,input_tokens,output_tokens[,feature][,user]")
    report.add_argument("--json", action="store_true", help="output JSON")
    report.add_argument(
        "--top", type=_non_negative_int, default=5,
        help="number of top cost drivers to show (default 5)",
    )
    add_pricing(report)

    budget = subparsers.add_parser(
        "budget",
        help="check monthly spend against a limit (exit 1 when over budget)",
    )
    budget.add_argument("usage_csv", help="usage CSV file (same format as report)")
    budget.add_argument(
        "--monthly-limit", type=_decimal_arg, required=True,
        help="monthly budget limit in USD, e.g. 100",
    )
    budget.add_argument("--json", action="store_true", help="output JSON")
    add_pricing(budget)

    compare = subparsers.add_parser(
        "compare", help="cost the same workload across all models, cheapest first"
    )
    compare.add_argument("--input-tokens", type=_non_negative_int, default=0)
    compare.add_argument("--output-tokens", type=_non_negative_int, default=0)
    compare.add_argument("--json", action="store_true", help="output JSON")
    add_pricing(compare)

    models = subparsers.add_parser(
        "models", help="list models and example prices in the pricing table"
    )
    models.add_argument("--json", action="store_true", help="output JSON")
    add_pricing(models)

    return parser


def _print_group_table(title: str, groups: list[GroupTotals]) -> None:
    print(f"\n{title}")
    if not groups:
        print("  (none)")
        return
    width = max(len(group.name) for group in groups)
    for group in groups:
        print(
            f"  {group.name:<{width}}  requests={group.requests:<6} "
            f"input={group.input_tokens:<10} output={group.output_tokens:<10} "
            f"cost={format_usd(group.cost)}"
        )


def _sorted_by_cost(groups: dict[str, GroupTotals]) -> list[GroupTotals]:
    return sorted(groups.values(), key=lambda g: (-g.cost, g.name))


def _cmd_estimate(args: argparse.Namespace, pricing_table: dict) -> int:
    pricing = pricing_table.get(args.model)
    if pricing is None:
        known = ", ".join(sorted(pricing_table))
        print(
            f"error: unknown model {args.model!r}. Known models: {known}. "
            "Add it via --pricing pricing.json.",
            file=sys.stderr,
        )
        return EXIT_ERROR

    input_tokens = args.input_tokens
    text_note = None
    if args.text:
        try:
            text = Path(args.text).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot read text file {args.text}: {exc}", file=sys.stderr)
            return EXIT_ERROR
        estimated = estimate_tokens_from_text(text)
        text_note = (
            f"input tokens estimated from {args.text} "
            f"({len(text)} chars / 4 heuristic, approximate): {estimated}"
        )
        input_tokens += estimated

    breakdown = calculate_cost(pricing, input_tokens, args.output_tokens)
    if args.json:
        payload = breakdown.to_dict()
        payload["pricing_note"] = PRICING_DISCLAIMER
        if text_note:
            payload["text_estimate_note"] = text_note
        print(json.dumps(payload, indent=2))
        return EXIT_OK

    print(f"Model:          {breakdown.model} ({breakdown.provider})")
    if text_note:
        print(f"Note:           {text_note}")
    print(f"Input tokens:   {breakdown.input_tokens:,}")
    print(f"Output tokens:  {breakdown.output_tokens:,}")
    print(
        f"Input cost:     {format_usd(breakdown.input_cost)}"
        f"  (${pricing.input_per_1m} per 1M tokens)"
    )
    print(
        f"Output cost:    {format_usd(breakdown.output_cost)}"
        f"  (${pricing.output_per_1m} per 1M tokens)"
    )
    print(f"Total cost:     {format_usd(breakdown.total_cost)}")
    print(f"Note: {PRICING_DISCLAIMER}")
    return EXIT_OK


def _cmd_report(args: argparse.Namespace, pricing_table: dict) -> int:
    report: UsageReport = report_from_csv(args.usage_csv, pricing_table)
    if args.json:
        payload = report.to_dict(top=args.top)
        payload["pricing_note"] = PRICING_DISCLAIMER
        print(json.dumps(payload, indent=2))
        return EXIT_OK

    print(f"Usage report: {args.usage_csv}")
    print(f"Requests:      {report.total_requests}")
    print(f"Input tokens:  {report.total_input_tokens:,}")
    print(f"Output tokens: {report.total_output_tokens:,}")
    print(f"Total cost:    {format_usd(report.total_cost)}")
    _print_group_table("By model:", _sorted_by_cost(report.by_model))
    _print_group_table(
        "By day:", [report.by_day[day] for day in sorted(report.by_day)]
    )
    _print_group_table("By feature:", _sorted_by_cost(report.by_feature))
    _print_group_table(
        f"Top cost drivers (top {args.top}):", report.top_cost_drivers(args.top)
    )
    if report.unknown_models:
        print(
            f"\nUnknown models ({report.unknown_requests} request(s), "
            "excluded from cost totals -- add pricing via --pricing):"
        )
        _print_group_table("", _sorted_by_cost(report.unknown_models))
    if report.skipped_rows:
        print(f"\nSkipped {report.skipped_rows} malformed row(s).")
    print(f"\nNote: {PRICING_DISCLAIMER}")
    return EXIT_OK


def _cmd_budget(args: argparse.Namespace, pricing_table: dict) -> int:
    rows, _skipped = parse_usage_csv(args.usage_csv)
    result = check_budget(rows, pricing_table, args.monthly_limit)
    if args.json:
        payload = result.to_dict()
        payload["pricing_note"] = PRICING_DISCLAIMER
        print(json.dumps(payload, indent=2))
    else:
        print(f"Budget check: {args.usage_csv}")
        print(f"Month:                 {result.month or '(no usage rows)'}")
        print(f"Monthly limit:         {format_usd(result.monthly_limit)}")
        print(f"Spend so far:          {format_usd(result.month_spend)}")
        print(f"Budget used:           {result.percent_used:.2f}%")
        print(
            f"Daily average:         {format_usd(result.daily_average)}"
            f"  ({result.days_observed} day(s) observed)"
        )
        print(
            f"Projected month-end:   {format_usd(result.projected_month_end)}"
            f"  ({result.projected_percent:.2f}% of limit,"
            f" {result.days_in_month}-day month)"
        )
        print(f"Alert level:           {result.alert_level}")
        if result.unknown_requests:
            print(
                f"Unknown-model requests excluded from spend: "
                f"{result.unknown_requests}"
            )
        if result.over_budget:
            print("OVER BUDGET: actual spend exceeds the monthly limit.")
        elif result.projected_over_budget:
            print("Warning: projected month-end spend exceeds the monthly limit.")
        print(f"Note: {PRICING_DISCLAIMER}")
    # Non-zero exit when actual spend is over budget, so this can gate CI/cron.
    return EXIT_OVER_BUDGET if result.over_budget else EXIT_OK


def _cmd_compare(args: argparse.Namespace, pricing_table: dict) -> int:
    breakdowns = compare_models(
        pricing_table, args.input_tokens, args.output_tokens
    )
    if args.json:
        print(
            json.dumps(
                {
                    "input_tokens": args.input_tokens,
                    "output_tokens": args.output_tokens,
                    "models": [b.to_dict() for b in breakdowns],
                    "pricing_note": PRICING_DISCLAIMER,
                },
                indent=2,
            )
        )
        return EXIT_OK

    print(
        f"Workload: {args.input_tokens:,} input tokens, "
        f"{args.output_tokens:,} output tokens (cheapest first)"
    )
    width = max((len(b.model) for b in breakdowns), default=0)
    for rank, breakdown in enumerate(breakdowns, start=1):
        print(
            f"  {rank:>2}. {breakdown.model:<{width}}  "
            f"({breakdown.provider})  total={format_usd(breakdown.total_cost)}"
            f"  input={format_usd(breakdown.input_cost)}"
            f"  output={format_usd(breakdown.output_cost)}"
        )
    print(f"Note: {PRICING_DISCLAIMER}")
    return EXIT_OK


def _cmd_models(args: argparse.Namespace, pricing_table: dict) -> int:
    ordered = [pricing_table[name] for name in sorted(pricing_table)]
    if args.json:
        print(
            json.dumps(
                {
                    "models": [pricing.to_dict() for pricing in ordered],
                    "pricing_note": PRICING_DISCLAIMER,
                },
                indent=2,
            )
        )
        return EXIT_OK
    print("Models (example prices, USD per 1M tokens):")
    width = max((len(p.model) for p in ordered), default=0)
    for pricing in ordered:
        print(
            f"  {pricing.model:<{width}}  ({pricing.provider})  "
            f"input=${pricing.input_per_1m}/1M  output=${pricing.output_per_1m}/1M"
        )
    print(f"Note: {PRICING_DISCLAIMER}")
    return EXIT_OK


_COMMANDS = {
    "estimate": _cmd_estimate,
    "report": _cmd_report,
    "budget": _cmd_budget,
    "compare": _cmd_compare,
    "models": _cmd_models,
}


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        pricing_table = load_pricing(getattr(args, "pricing", None))
        return _COMMANDS[args.command](args, pricing_table)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
