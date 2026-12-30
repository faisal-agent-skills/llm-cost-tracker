"""Monthly budget checks with month-end spend projection.

Projection method: take the most recent calendar month present in the
usage log, divide that month's spend by the number of distinct days with
usage in that month to get a daily average, then multiply by the number
of days in the month. This is a simple linear projection -- it assumes
future days look like the days observed so far.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from .costs import calculate_cost, format_money
from .pricing import ModelPricing
from .report import UsageRow

ALERT_OK = "ok"
ALERT_WARNING = "warning"
ALERT_CRITICAL = "critical"

# Alert thresholds, as a percentage of the monthly limit.
WARNING_THRESHOLD_PERCENT = Decimal("80")
CRITICAL_THRESHOLD_PERCENT = Decimal("100")


@dataclass(frozen=True)
class BudgetResult:
    """Result of a monthly budget check."""

    monthly_limit: Decimal
    month: str  # "YYYY-MM" of the most recent month in the log, or "" if empty
    month_spend: Decimal
    days_observed: int
    days_in_month: int
    daily_average: Decimal
    projected_month_end: Decimal
    percent_used: Decimal
    projected_percent: Decimal
    alert_level: str
    unknown_requests: int = 0

    @property
    def over_budget(self) -> bool:
        """True when actual spend this month already exceeds the limit."""
        return self.month_spend > self.monthly_limit

    @property
    def projected_over_budget(self) -> bool:
        """True when projected month-end spend exceeds the limit."""
        return self.projected_month_end > self.monthly_limit

    def to_dict(self) -> dict:
        """Return a JSON-serialisable representation (money as strings)."""
        return {
            "month": self.month,
            "monthly_limit_usd": format_money(self.monthly_limit),
            "month_spend_usd": format_money(self.month_spend),
            "days_observed": self.days_observed,
            "days_in_month": self.days_in_month,
            "daily_average_usd": format_money(self.daily_average),
            "projected_month_end_usd": format_money(self.projected_month_end),
            "percent_used": f"{self.percent_used:.2f}",
            "projected_percent": f"{self.projected_percent:.2f}",
            "alert_level": self.alert_level,
            "over_budget": self.over_budget,
            "projected_over_budget": self.projected_over_budget,
            "unknown_requests": self.unknown_requests,
        }


def alert_level_for(percent_used: Decimal, projected_percent: Decimal) -> str:
    """Map spend percentages to ok / warning / critical.

    The worse of actual and projected percentage decides the level, so a
    fast burn rate warns before the limit is actually crossed.
    """
    worst = max(percent_used, projected_percent)
    if worst >= CRITICAL_THRESHOLD_PERCENT:
        return ALERT_CRITICAL
    if worst >= WARNING_THRESHOLD_PERCENT:
        return ALERT_WARNING
    return ALERT_OK


def check_budget(
    rows: Iterable[UsageRow],
    pricing_table: dict[str, ModelPricing],
    monthly_limit: Decimal,
) -> BudgetResult:
    """Check the most recent month in ``rows`` against ``monthly_limit``.

    Rows with unknown models are counted in ``unknown_requests`` and
    excluded from spend (they cannot be priced). Raises ``ValueError``
    for a non-positive limit.
    """
    if monthly_limit <= 0:
        raise ValueError("monthly limit must be greater than zero")

    row_list = list(rows)
    if not row_list:
        return BudgetResult(
            monthly_limit=monthly_limit,
            month="",
            month_spend=Decimal("0"),
            days_observed=0,
            days_in_month=0,
            daily_average=Decimal("0"),
            projected_month_end=Decimal("0"),
            percent_used=Decimal("0"),
            projected_percent=Decimal("0"),
            alert_level=ALERT_OK,
        )

    latest = max(row.date for row in row_list)
    month_rows = [
        row
        for row in row_list
        if row.date.year == latest.year and row.date.month == latest.month
    ]
    days_in_month = calendar.monthrange(latest.year, latest.month)[1]
    days_observed = len({row.date for row in month_rows})

    month_spend = Decimal("0")
    unknown_requests = 0
    for row in month_rows:
        pricing = pricing_table.get(row.model)
        if pricing is None:
            unknown_requests += 1
            continue
        month_spend += calculate_cost(
            pricing, row.input_tokens, row.output_tokens
        ).total_cost

    daily_average = (
        month_spend / Decimal(days_observed) if days_observed else Decimal("0")
    )
    projected = daily_average * Decimal(days_in_month)
    percent_used = month_spend / monthly_limit * Decimal("100")
    projected_percent = projected / monthly_limit * Decimal("100")

    return BudgetResult(
        monthly_limit=monthly_limit,
        month=f"{latest.year:04d}-{latest.month:02d}",
        month_spend=month_spend,
        days_observed=days_observed,
        days_in_month=days_in_month,
        daily_average=daily_average,
        projected_month_end=projected,
        percent_used=percent_used,
        projected_percent=projected_percent,
        alert_level=alert_level_for(percent_used, projected_percent),
        unknown_requests=unknown_requests,
    )
