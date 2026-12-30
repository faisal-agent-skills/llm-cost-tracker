"""Parse usage-log CSV files and aggregate costs.

Expected CSV columns (header row required)::

    date,model,input_tokens,output_tokens[,feature][,user]

``date`` is an ISO date (``YYYY-MM-DD``). ``feature`` and ``user`` are
optional. Rows whose model is not in the pricing table are reported
separately as "unknown" -- they never crash the report and their tokens
are excluded from cost totals (there is no price to cost them with).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Union

from .costs import calculate_cost, format_money
from .pricing import ModelPricing

PathLike = Union[str, Path]
REQUIRED_COLUMNS = ("date", "model", "input_tokens", "output_tokens")
UNSPECIFIED = "(unspecified)"


@dataclass(frozen=True)
class UsageRow:
    """One parsed usage-log row."""

    date: date
    model: str
    input_tokens: int
    output_tokens: int
    feature: str = UNSPECIFIED
    user: str = UNSPECIFIED


@dataclass
class GroupTotals:
    """Aggregated tokens and cost for one group (model/day/feature/user)."""

    name: str
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal("0")

    def add(self, row: UsageRow, cost: Decimal) -> None:
        self.requests += 1
        self.input_tokens += row.input_tokens
        self.output_tokens += row.output_tokens
        self.cost += cost

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": format_money(self.cost),
        }


@dataclass
class UsageReport:
    """Aggregated report over a set of usage rows."""

    total_requests: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost: Decimal = Decimal("0")
    by_model: dict[str, GroupTotals] = field(default_factory=dict)
    by_day: dict[str, GroupTotals] = field(default_factory=dict)
    by_feature: dict[str, GroupTotals] = field(default_factory=dict)
    by_user: dict[str, GroupTotals] = field(default_factory=dict)
    unknown_models: dict[str, GroupTotals] = field(default_factory=dict)
    skipped_rows: int = 0

    @property
    def unknown_requests(self) -> int:
        return sum(group.requests for group in self.unknown_models.values())

    def top_cost_drivers(self, limit: int = 5) -> list[GroupTotals]:
        """Models ranked by total cost, most expensive first."""
        ranked = sorted(
            self.by_model.values(), key=lambda g: (-g.cost, g.name)
        )
        return ranked[:limit] if limit > 0 else ranked

    def to_dict(self, top: int = 5) -> dict:
        """Return a JSON-serialisable representation (money as strings)."""

        def sorted_groups(groups: dict[str, GroupTotals]) -> list[dict]:
            return [
                group.to_dict()
                for group in sorted(groups.values(), key=lambda g: (-g.cost, g.name))
            ]

        return {
            "total_requests": self.total_requests,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_cost_usd": format_money(self.total_cost),
            "by_model": sorted_groups(self.by_model),
            "by_day": [
                self.by_day[day].to_dict() for day in sorted(self.by_day)
            ],
            "by_feature": sorted_groups(self.by_feature),
            "by_user": sorted_groups(self.by_user),
            "top_cost_drivers": [
                group.to_dict() for group in self.top_cost_drivers(top)
            ],
            "unknown_models": sorted_groups(self.unknown_models),
            "unknown_requests": self.unknown_requests,
            "skipped_rows": self.skipped_rows,
        }


def _parse_int(value: str | None, *, column: str, line: int) -> int:
    text = (value or "").strip().replace(",", "").replace("_", "")
    try:
        number = int(text)
    except ValueError as exc:
        raise ValueError(
            f"line {line}: {column} must be an integer, got {value!r}"
        ) from exc
    if number < 0:
        raise ValueError(f"line {line}: {column} must not be negative")
    return number


def parse_usage_csv(path: PathLike) -> tuple[list[UsageRow], int]:
    """Parse a usage CSV file.

    Returns ``(rows, skipped_rows)``. Blank lines are ignored. Rows with
    an unparseable date or token count are skipped and counted rather
    than aborting the whole report; a missing required column is a
    hard error because nothing can be interpreted reliably.
    """
    csv_path = Path(path)
    try:
        handle = csv_path.open(newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"cannot read usage file {csv_path}: {exc}") from exc

    rows: list[UsageRow] = []
    skipped = 0
    with handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"usage file {csv_path} is empty (no header row)")
        # Normalise header names so " Input_Tokens " still works.
        field_map = {
            (name or "").strip().lower(): name for name in reader.fieldnames
        }
        missing = [c for c in REQUIRED_COLUMNS if c not in field_map]
        if missing:
            raise ValueError(
                "usage CSV is missing required column(s): "
                + ", ".join(missing)
                + f" (found: {', '.join(reader.fieldnames)})"
            )

        def cell(raw: dict, column: str) -> str:
            value = raw.get(field_map[column]) if column in field_map else None
            return (value or "").strip()

        for line_number, raw in enumerate(reader, start=2):
            if raw is None or all(
                not (value or "").strip() for value in raw.values() if value
            ):
                continue  # blank line
            try:
                row_date = date.fromisoformat(cell(raw, "date"))
                model = cell(raw, "model")
                if not model:
                    raise ValueError(f"line {line_number}: model is empty")
                rows.append(
                    UsageRow(
                        date=row_date,
                        model=model,
                        input_tokens=_parse_int(
                            cell(raw, "input_tokens"),
                            column="input_tokens",
                            line=line_number,
                        ),
                        output_tokens=_parse_int(
                            cell(raw, "output_tokens"),
                            column="output_tokens",
                            line=line_number,
                        ),
                        feature=cell(raw, "feature") or UNSPECIFIED,
                        user=cell(raw, "user") or UNSPECIFIED,
                    )
                )
            except ValueError:
                skipped += 1
    return rows, skipped


def build_report(
    rows: Iterable[UsageRow],
    pricing_table: dict[str, ModelPricing],
    skipped_rows: int = 0,
) -> UsageReport:
    """Aggregate usage rows into totals by model, day, feature, and user."""
    report = UsageReport(skipped_rows=skipped_rows)
    groups: dict[str, dict[str, GroupTotals]] = {
        "by_model": report.by_model,
        "by_day": report.by_day,
        "by_feature": report.by_feature,
        "by_user": report.by_user,
        "unknown_models": report.unknown_models,
    }

    def group_for(bucket: str, name: str) -> GroupTotals:
        bucket_groups = groups[bucket]
        if name not in bucket_groups:
            bucket_groups[name] = GroupTotals(name=name)
        return bucket_groups[name]

    for row in rows:
        report.total_requests += 1
        report.total_input_tokens += row.input_tokens
        report.total_output_tokens += row.output_tokens

        pricing = pricing_table.get(row.model)
        if pricing is None:
            # Unknown model: track its tokens, exclude it from cost totals.
            group_for("unknown_models", row.model).add(row, Decimal("0"))
            continue

        cost = calculate_cost(pricing, row.input_tokens, row.output_tokens).total_cost
        report.total_cost += cost
        group_for("by_model", row.model).add(row, cost)
        group_for("by_day", row.date.isoformat()).add(row, cost)
        group_for("by_feature", row.feature).add(row, cost)
        group_for("by_user", row.user).add(row, cost)

    return report


def report_from_csv(
    path: PathLike, pricing_table: dict[str, ModelPricing]
) -> UsageReport:
    """Parse a usage CSV file and build its report in one step."""
    rows, skipped = parse_usage_csv(path)
    return build_report(rows, pricing_table, skipped_rows=skipped)
