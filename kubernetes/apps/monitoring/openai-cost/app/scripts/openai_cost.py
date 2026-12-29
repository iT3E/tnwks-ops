#!/usr/bin/env python3
"""Publish this month's OpenAI organization cost without logging cost data.

    python3 -I openai_cost.py

Environment: OPENAI_ADMIN_KEY, PUSHGATEWAY_URL.

Reads the daily cost buckets of the organization since 00:00 UTC on the 1st
of this month, grouped by line item (docs/operations/openai-cost.md), and PUTs
the month-to-date cost of each line item, the total of the current UTC day and
the collection time to the Pushgateway group openai_cost. Every page is read
and summed before the push, so an HTTP or parse error pushes nothing.
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://api.openai.com/v1/organization/costs"
# One bucket a day: a month fits in one page. More pages mean a paging bug.
PAGE_LIMIT = 31
MAX_PAGES = 20
# Line items past the largest TOP_LINE_ITEMS are summed into OTHER, so the
# number of series stays bounded whatever OpenAI adds.
TOP_LINE_ITEMS = 20
OTHER = "other"
# A cost with no line item (the API allows null) keeps its amount.
UNATTRIBUTED = "unattributed"


def month_start(now):
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def day_start(now):
    return datetime(now.year, now.month, now.day, tzinfo=timezone.utc)


def get(url, key):
    request = Request(url, headers={"Authorization": f"Bearer {key}"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def pages(since, key, fetch=get):
    """The buckets of each page of the organization's costs since since."""
    query = {
        "start_time": int(since.timestamp()),
        "bucket_width": "1d",
        "group_by": "line_item",
        "limit": PAGE_LIMIT,
    }
    for _ in range(MAX_PAGES):
        document = fetch(f"{API}?{urlencode(query)}", key)
        yield document["data"]
        if not document.get("has_more"):
            return
        cursor = document.get("next_page")
        if not cursor:
            raise ValueError("OpenAI reported more costs without a next page.")
        query = {**query, "page": cursor}
    raise ValueError(f"More than {MAX_PAGES} pages of costs this month.")


def usd(amount):
    if str(amount["currency"]).lower() != "usd":
        raise ValueError("Expected a USD amount.")
    value = Decimal(str(amount["value"]))
    if not value.is_finite():
        raise ValueError("Expected a finite amount.")
    return value


def totals(buckets, since, today):
    """(month-to-date cost by line item, cost of today) from pages of buckets."""
    month = {}
    today_total = Decimal(0)
    since_s, today_s = int(since.timestamp()), int(today.timestamp())
    for page in buckets:
        for bucket in page:
            start = int(bucket["start_time"])
            if start < since_s:
                continue
            for result in bucket["results"]:
                value = usd(result["amount"])
                item = result.get("line_item") or UNATTRIBUTED
                month[item] = month.get(item, Decimal(0)) + value
                if start >= today_s:
                    today_total += value
    return month, today_total


def bounded(month, top=TOP_LINE_ITEMS):
    """The largest top line items, the rest summed as OTHER."""
    ranked = sorted(month.items(), key=lambda item: (-item[1], item[0]))
    kept = dict(ranked[:top])
    if len(ranked) > top:
        kept[OTHER] = kept.get(OTHER, Decimal(0)) + sum((value for _, value in ranked[top:]), Decimal(0))
    return kept


def label(value):
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def number(value):
    return format(value, "f")


def render(month, today, collected_at):
    lines = []
    items = bounded(month)
    if items:
        lines.append("# TYPE tnwks_openai_cost_month_usd gauge")
        lines += [f'tnwks_openai_cost_month_usd{{line_item="{label(item)}"}} {number(value)}'
                  for item, value in sorted(items.items())]
    lines += [
        "# TYPE tnwks_openai_cost_today_usd gauge",
        f"tnwks_openai_cost_today_usd {number(today)}",
        "# TYPE tnwks_openai_cost_collected_timestamp_seconds gauge",
        f"tnwks_openai_cost_collected_timestamp_seconds {int(collected_at)}",
    ]
    return "\n".join(lines) + "\n"


def missing_scopes(error):
    """The scopes that a 403 of OpenAI names, and no other part of its body."""
    try:
        body = error.read(10_000).decode(errors="replace")
    except (OSError, ValueError):
        return []
    named = re.search(r"Missing scopes: ((?:api(?:\.[a-z_]+)+(?:, *)?)+)", body)
    return re.findall(r"api(?:\.[a-z_]+)+", named[1]) if named else []


def main():
    key = os.environ.get("OPENAI_ADMIN_KEY", "")
    if not key:
        raise SystemExit("OPENAI_ADMIN_KEY is empty: the Secret openai-cost-admin-key doesn't give it to this job.")

    collected_at = time.time()
    now = datetime.fromtimestamp(collected_at, timezone.utc)
    try:
        month, today = totals(pages(month_start(now), key), month_start(now), day_start(now))
    except HTTPError as error:
        # The status and the missing scopes only: the body could quote the key.
        scopes = missing_scopes(error)
        raise SystemExit(
            f"OpenAI returned HTTP {error.code} for the organization costs. "
            "401: the admin key is invalid or revoked; 403: it can't read usage and costs."
            + (f" Missing scopes: {', '.join(scopes)}." if scopes else "")
            + ("" if key.startswith("sk-admin-") else " The key isn't an admin key (sk-admin-...).")
        ) from None
    except (KeyError, ValueError, TypeError, AttributeError, InvalidOperation,
            URLError, TimeoutError, OSError) as error:
        detail = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else type(error).__name__
        raise SystemExit(f"Could not read the OpenAI organization costs ({detail}).") from None

    # PUT replaces the whole group: a line item gone this month is cleared.
    request = Request(
        f'{os.environ["PUSHGATEWAY_URL"]}/metrics/job/openai_cost',
        data=render(month, today, collected_at).encode(),
        method="PUT",
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )
    try:
        with urlopen(request, timeout=30):
            pass
    except (URLError, TimeoutError):
        raise SystemExit("Could not publish the OpenAI cost snapshot.") from None
    print(f"Published the OpenAI cost snapshot ({len(bounded(month))} line items this month).")


if __name__ == "__main__":
    main()
