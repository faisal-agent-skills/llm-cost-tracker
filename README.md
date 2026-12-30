# LLM Cost Tracker — LLM Cost Calculator & OpenAI / Claude / Gemini API Cost Tracker

Calculate and track **OpenAI API costs, Claude token costs, and Gemini API
costs** from token counts or usage logs — with model price comparison and
**AI API budget alerts**. A zero-dependency Python CLI for anyone who needs
an **LLM cost calculator**, an **OpenAI API cost tracker**, or a simple way
to keep an **AI API budget** under control.

**Keywords:** LLM cost calculator · OpenAI API cost tracker · Claude token
cost · Gemini API pricing · AI API budget · token cost calculator ·
LLM usage tracking · API spend alerts

## Features

- **Estimate** the cost of one workload on one model (input + output tokens),
  or roughly estimate input tokens from a text file (chars/4 heuristic).
- **Report** on a usage-log CSV: totals by model, by day, and by feature,
  top cost drivers, JSON output. Unknown models are reported separately
  instead of crashing the report.
- **Budget** check: projected month-end spend from your daily average,
  percent of budget used, `ok` / `warning` / `critical` alert levels, and a
  non-zero exit code when you are over budget (CI/cron friendly).
- **Compare** the same workload across every model in the pricing table,
  cheapest first — find the cheapest model for your token mix.
- **Exact money math** with Python `Decimal`. Python 3 standard library
  only, zero dependencies.

## ⚠️ Pricing disclaimer

> The built-in pricing table contains **example prices only** (USD per
> 1 million input/output tokens). They are **not guaranteed to be current**.
> Provider pricing changes frequently and can vary by region, tier, cached
> tokens, batch mode, and context length. **Verify prices with the
> provider** and override them with your own `--pricing pricing.json` file
> before using these numbers for billing or financial decisions.

## Install

Requires Python 3.10+. No dependencies.

```bash
git clone https://github.com/faisal-agent-skills/llm-cost-tracker.git
cd llm-cost-tracker
python3 -m llm_cost_tracker --help
```

Or install it as a package (adds an `llm-cost-tracker` command):

```bash
pip install .
llm-cost-tracker --help
```

## Usage

### Estimate one workload

```bash
python3 -m llm_cost_tracker estimate --model gpt-4o --input-tokens 100000 --output-tokens 50000
```

```text
Model:          gpt-4o (OpenAI)
Input tokens:   100,000
Output tokens:  50,000
Input cost:     $0.250000  ($2.50 per 1M tokens)
Output cost:    $0.500000  ($10.00 per 1M tokens)
Total cost:     $0.750000
Note: Example prices only -- verify with the provider and override with --pricing pricing.json. Prices are not guaranteed current.
```

Estimate input tokens from a prompt/document file instead (approximate —
chars/4 heuristic, real tokenisers vary by model and language):

```bash
python3 -m llm_cost_tracker estimate --model claude-sonnet-4 --text prompt.txt --output-tokens 1000
```

### Report on a usage log

CSV format (header required; `feature` and `user` optional):

```csv
date,model,input_tokens,output_tokens,feature,user
2026-01-01,gpt-4o,120000,45000,chat,alice
2026-01-01,gpt-4o-mini,800000,300000,chat,bob
```

```bash
python3 -m llm_cost_tracker report examples/usage.csv
python3 -m llm_cost_tracker report examples/usage.csv --json
```

```text
Usage report: examples/usage.csv
Requests:      8
Input tokens:  4,215,000
Output tokens: 1,320,000
Total cost:    $5.592500

By model:
  gpt-4o            requests=3      input=360000     output=135000     cost=$2.250000
  gemini-2.5-flash  requests=1      input=2000000    output=500000     cost=$1.850000
  claude-sonnet-4   requests=2      input=105000     output=35000      cost=$0.840000
  gpt-4o-mini       requests=2      input=1750000    output=650000     cost=$0.652500

By day:
  2026-01-01  requests=3      input=980000     output=365000     cost=$1.530000
  2026-01-02  requests=3      input=2195000    output=575000     cost=$3.185000
  2026-01-03  requests=2      input=1040000    output=380000     cost=$0.877500

By feature:
  chat                 requests=4      input=2020000    output=755000     cost=$2.377500
  embeddings-pipeline  requests=1      input=2000000    output=500000     cost=$1.850000
  summarize            requests=2      input=105000     output=35000      cost=$0.840000
  support-replies      requests=1      input=90000      output=30000      cost=$0.525000
...
```

Rows with a model that is not in the pricing table are listed under
"Unknown models" and excluded from cost totals. Malformed rows are skipped
and counted. Add `--top N` to change how many top cost drivers are shown.

### Budget check with alerts

```bash
python3 -m llm_cost_tracker budget examples/usage.csv --monthly-limit 100
```

```text
Budget check: examples/usage.csv
Month:                 2026-01
Monthly limit:         $100.000000
Spend so far:          $5.592500
Budget used:           5.59%
Daily average:         $1.864167  (3 day(s) observed)
Projected month-end:   $57.789167  (57.79% of limit, 31-day month)
Alert level:           ok
Note: Example prices only -- verify with the provider and override with --pricing pricing.json. Prices are not guaranteed current.
```

How it works: the most recent month in the log is checked. Daily average =
that month's spend ÷ distinct days with usage; projected month-end = daily
average × days in the month. Alert levels: `ok` below 80% of the limit,
`warning` at 80%+, `critical` at 100%+ (the worse of actual and projected
percent decides). **Exit code is non-zero when actual spend is over
budget**, so you can gate a cron job or CI pipeline on it:

```bash
python3 -m llm_cost_tracker budget usage.csv --monthly-limit 100 || echo "over budget!"
```

### Compare models for the same workload

```bash
python3 -m llm_cost_tracker compare --input-tokens 1000000 --output-tokens 500000
```

```text
Workload: 1,000,000 input tokens, 500,000 output tokens (cheapest first)
   1. gemini-2.0-flash  (Google)  total=$0.300000  input=$0.100000  output=$0.200000
   2. gpt-4o-mini       (OpenAI)  total=$0.450000  input=$0.150000  output=$0.300000
   3. deepseek-chat     (DeepSeek)  total=$0.820000  input=$0.270000  output=$0.550000
   4. gpt-4.1-mini      (OpenAI)  total=$1.200000  input=$0.400000  output=$0.800000
   5. gemini-2.5-flash  (Google)  total=$1.550000  input=$0.300000  output=$1.250000
...
```

### List models / override prices

```bash
python3 -m llm_cost_tracker models
python3 -m llm_cost_tracker report usage.csv --pricing examples/pricing.json
```

Your pricing file (USD per 1M tokens) replaces matching built-in models and
can add new ones; unmentioned built-in models are kept:

```json
{
  "gpt-4o": {"provider": "OpenAI", "input_per_1m": 2.5, "output_per_1m": 10.0},
  "my-custom-model": {"provider": "Custom", "input_per_1m": "1.00", "output_per_1m": "2.00"}
}
```

Every subcommand accepts `--pricing FILE` (before or after the subcommand)
and most accept `--json` for machine-readable output (money values are
strings to preserve exact Decimal precision).

## Use as a library

```python
from decimal import Decimal
from llm_cost_tracker import load_pricing, calculate_cost, check_budget, parse_usage_csv

pricing = load_pricing("pricing.json")          # or load_pricing() for examples
breakdown = calculate_cost(pricing["gpt-4o"], input_tokens=100_000, output_tokens=50_000)
print(breakdown.total_cost)                     # Decimal, exact

rows, skipped = parse_usage_csv("usage.csv")
result = check_budget(rows, pricing, Decimal("100"))
print(result.alert_level, result.projected_month_end)
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Support & custom work

Need this wired into your own stack? I offer custom setup and development:

- **Custom cost dashboard** — daily/weekly spend reports by model, feature,
  team, or customer, delivered to email/Slack or as a web dashboard.
- **Budget alerts setup** — scheduled checks with Slack/email/webhook
  alerts before your OpenAI / Claude / Gemini bill surprises you.
- **Usage-log integration** — connect your app's logs or provider exports
  to this tracker, with your real negotiated pricing.
- **Model cost optimisation** — find which workloads can move to a cheaper
  model without hurting quality.

Open an issue on this repository describing what you need, or support the
project via [GitHub Sponsors](https://github.com/sponsors/faisal-agent-skills).
Bug reports and pricing-table update pull requests are welcome too — please
include a link to the provider's pricing page.

## License

MIT — see [LICENSE](LICENSE).
