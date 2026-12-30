"""LLM Cost Tracker: calculate and track LLM API token costs.

Calculate OpenAI / Claude / Gemini API costs from token counts or usage
logs, compare models, and check monthly budgets. Built-in prices are
examples only -- verify with the provider and override via a pricing
JSON file.
"""

from .budget import BudgetResult, check_budget
from .costs import CostBreakdown, calculate_cost, compare_models, estimate_tokens_from_text
from .pricing import ModelPricing, default_pricing, load_pricing
from .report import UsageReport, UsageRow, build_report, parse_usage_csv, report_from_csv

__version__ = "0.1.0"

__all__ = [
    "BudgetResult",
    "CostBreakdown",
    "ModelPricing",
    "UsageReport",
    "UsageRow",
    "__version__",
    "build_report",
    "calculate_cost",
    "check_budget",
    "compare_models",
    "default_pricing",
    "estimate_tokens_from_text",
    "load_pricing",
    "parse_usage_csv",
    "report_from_csv",
]
