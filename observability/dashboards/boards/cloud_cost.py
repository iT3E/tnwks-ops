"""Consolidated AWS spend and the monthly budget that triggers the AWS action,
and the spend of the OpenAI organization (docs/operations/openai-cost.md)."""

from __future__ import annotations

from ..model import Board, p
from ..queries import metric, selector
from .ai import CALLERS, TOKENS_IN, TOKENS_OUT


def budget_metric(name: str) -> str:
    return metric(f"tnwks_aws_budget_{name}", 'exported_job="aws_budget"')


COLLECTED = budget_metric("collected_timestamp_seconds")
FRESH = f"((time() - {COLLECTED} < 50400) and (month({COLLECTED}) == scalar(month())))"
ACTUAL = f"({budget_metric('actual_usd')} and {FRESH})"
FORECAST = f"({budget_metric('forecast_usd')} and {FRESH})"
LIMIT = f"({budget_metric('limit_usd')} and {FRESH})"


def openai_metric(name: str, extra: str = "") -> str:
    return metric(f"tnwks_openai_cost_{name}", 'exported_job="openai_cost"' + (f",{extra}" if extra else ""))


# The same freshness as AWS: a snapshot of this UTC month less than 14 hours old.
OPENAI_COLLECTED = openai_metric("collected_timestamp_seconds")
OPENAI_FRESH = (f"((time() - {OPENAI_COLLECTED} < 50400) and "
                f"(month({OPENAI_COLLECTED}) == scalar(month())))")
# Today's total is of the snapshot's UTC day, so it also needs a snapshot of today.
OPENAI_TODAY_FRESH = f"({OPENAI_FRESH} and (day_of_month({OPENAI_COLLECTED}) == scalar(day_of_month())))"
# One series per line item; the collection gauge has no line_item label.
LINE_ITEMS = f"({openai_metric('month_usd')} and on (k8s_cluster) {OPENAI_FRESH})"
# A fresh snapshot with no line item yet this month is $0, not unknown.
OPENAI_MONTH = f"sum by (k8s_cluster) ({LINE_ITEMS}) or sum by (k8s_cluster) (0 * {OPENAI_FRESH})"
OPENAI_TODAY = f"({openai_metric('today_usd')} and {OPENAI_TODAY_FRESH})"
REALTIME_MONTH = (f"sum({openai_metric('month_usd', 'line_item=~\"(?i).*realtime.*\"')} "
                  f"and on (k8s_cluster) {OPENAI_FRESH})")
# OpenAI sees one key, the model gateway's. Each gateway key's realtime tokens,
# weighted by list price per million (input 32, output 64), give its share.
REALTIME_CALLERS = f'{CALLERS},requested_model=~"gpt-realtime.*"'


def realtime_weight(by: str) -> str:
    return (f"(32 * sum by ({by}) (increase({selector(TOKENS_IN, REALTIME_CALLERS)}[$__range])) + "
            f"64 * sum by ({by}) (increase({selector(TOKENS_OUT, REALTIME_CALLERS)}[$__range])))")


REALTIME_BY_KEY = (f"{realtime_weight('api_key_alias')} / on () group_left () "
                   f"(sum({realtime_weight('api_key_alias')}) > 0) * on () group_left () {REALTIME_MONTH}")


def board() -> Board:
    return Board(
        "tnwks-cloud-cost", "Cloud Cost", "cloud-cost", "l2",
        "How much have the AWS and OpenAI organizations spent this month, and how close is AWS to its budget?",
        {
            "AWS": [
                p("Month-to-date spend", ACTUAL, "currencyUSD",
                  "Consolidated cost recorded by AWS Budgets for the current UTC calendar month.", "stat"),
                p("Monthly budget", LIMIT, "currencyUSD",
                  "The limit read from the AWS budget. Actual spend at the threshold triggers the provisioning restriction.",
                  "stat"),
                p("Budget used", f"{ACTUAL} / {LIMIT}", "percentunit",
                  "Recorded month-to-date spend as a share of the monthly budget.", "stat"),
                p("Budget remaining", f"{LIMIT} - {ACTUAL}", "currencyUSD",
                  "Budget less recorded spend. A negative amount means the budget has been exceeded.", "stat"),
                p("Projected month-end spend", FORECAST, "currencyUSD",
                  "AWS Budgets' month-end forecast. AWS may need more history before publishing it.",
                  "stat", empty="Unknown — forecast unavailable"),
                p("Last successful collection", f"{COLLECTED} * 1000", "dateTimeAsIso",
                  "The runner reads AWS every four hours. Current cost panels require a snapshot from this UTC month "
                  "less than 14 hours old. AWS billing figures can lag behind that read.", "stat"),
                p("Month-to-date spend over time", ACTUAL, "currencyUSD",
                  "Recorded spend at each observation. The total resets each UTC month. "
                  "Gaps indicate missing or stale snapshots."),
                p("Month-end forecast over time", FORECAST, "currencyUSD",
                  "AWS's projected full-month spend at each observation.",
                  empty="Unknown — forecast unavailable"),
            ],
            "OpenAI": [
                p("Month-to-date spend", OPENAI_MONTH, "currencyUSD",
                  "Cost the OpenAI Costs API reports for the organization in the current UTC calendar month, the sum "
                  "of its line items. A fresh snapshot with no cost yet reads $0.", "stat"),
                p("Today's spend", OPENAI_TODAY, "currencyUSD",
                  "Cost of the current UTC day so far. OpenAI's cost data can lag by up to a day, so today often "
                  "reads low until the next day.", "stat"),
                p("Last successful collection", f"{OPENAI_COLLECTED} * 1000", "dateTimeAsIso",
                  "The runner reads OpenAI every four hours. Current cost panels require a snapshot from this UTC "
                  "month less than 14 hours old; today's spend also needs one from today. OpenAI cost data can lag "
                  "up to a day behind that read.", "stat"),
                p("Spend by line item", f"sum by (k8s_cluster, line_item) ({LINE_ITEMS})", "currencyUSD",
                  "Month-to-date cost by OpenAI line item (model and kind of usage). Past the 20 largest, the rest "
                  "are summed as other.", "table", column="Spend", sort="desc"),
                p("Realtime voice cost by agent", REALTIME_BY_KEY, "currencyUSD",
                  "An allocation, not a measurement: OpenAI sees one key, the model gateway's, so it can't split the "
                  "cost by agent. This month's realtime line items are split by each gateway key's share of the "
                  "gpt-realtime tokens in the selected range (30 days by default), weighted by list price per "
                  "million tokens (input 32, output 64). The key of the metrics scrape is left out.",
                  "table", column="Cost", sort="desc"),
            ],
        },
        "Observability", sections=True, time_from="now-30d",
    )
