"""Tests for kubernetes/apps/monitoring/openai-cost/app/scripts/openai_cost.py."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import ClassVar
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

SCRIPT = Path(__file__).resolve().parents[2] / "kubernetes/apps/monitoring/openai-cost/app/scripts/openai_cost.py"
spec = importlib.util.spec_from_file_location("openai_cost", SCRIPT)
cost = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cost)

SINCE = datetime(2026, 12, 1, tzinfo=UTC)
TODAY = datetime(2026, 12, 20, tzinfo=UTC)
KEY = "sk-admin-secret-key-value"
DAY = 86400


def result(value, line_item="gpt-realtime-2.1, audio input", currency="usd"):
    return {"object": "organization.costs.result", "amount": {"value": value, "currency": currency},
            "line_item": line_item, "project_id": None}


def bucket(start, *results):
    return {"object": "bucket", "start_time": int(start.timestamp()), "end_time": int(start.timestamp()) + DAY,
            "results": list(results)}


def metrics(text: str) -> dict[str, str]:
    return dict(line.rsplit(" ", 1) for line in text.splitlines() if line and not line.startswith("#"))


class Starts(unittest.TestCase):
    def test_month_and_day_start_utc(self):
        now = datetime(2026, 12, 20, 23, 59, tzinfo=UTC)
        self.assertEqual(cost.month_start(now), SINCE)
        self.assertEqual(cost.day_start(now), TODAY)


class Pages(unittest.TestCase):
    def test_follows_next_page_with_the_same_query_and_keeps_the_key_out_of_the_url(self):
        urls = []

        def fetch(url, key):
            self.assertEqual(key, KEY)
            urls.append(url)
            number = len(urls)
            return {"object": "page", "data": [bucket(SINCE, result(1))],
                    "has_more": number < 3, "next_page": f"page_{number + 1}" if number < 3 else None}

        self.assertEqual(len(list(cost.pages(SINCE, KEY, fetch))), 3)
        first = parse_qs(urlsplit(urls[0]).query)
        self.assertTrue(urls[0].startswith("https://api.openai.com/v1/organization/costs?"))
        self.assertEqual(first, {"start_time": [str(int(SINCE.timestamp()))], "bucket_width": ["1d"],
                                 "group_by": ["line_item"], "limit": ["31"]})
        third = parse_qs(urlsplit(urls[2]).query)
        self.assertEqual(third["page"], ["page_3"])
        self.assertEqual(third["group_by"], ["line_item"])
        self.assertNotIn(KEY, "".join(urls))

    def test_more_without_a_cursor_fails(self):
        def fetch(url, key):
            return {"data": [], "has_more": True, "next_page": None}

        with self.assertRaises(ValueError):
            list(cost.pages(SINCE, KEY, fetch))

    def test_too_many_pages_fails(self):
        def fetch(url, key):
            return {"data": [], "has_more": True, "next_page": "again"}

        with self.assertRaises(ValueError):
            list(cost.pages(SINCE, KEY, fetch))


class Totals(unittest.TestCase):
    def test_sums_line_items_over_the_month_and_today_alone(self):
        pages = [
            [bucket(SINCE, result(0.1), result(0.25, "gpt-realtime-2.1, audio output")),
             bucket(datetime(2026, 12, 19, tzinfo=UTC), result(0.2))],
            [bucket(TODAY, result(0.3), result(0.05, None))],
        ]
        month, today = cost.totals(pages, SINCE, TODAY)
        self.assertEqual(month, {"gpt-realtime-2.1, audio input": Decimal("0.6"),
                                 "gpt-realtime-2.1, audio output": Decimal("0.25"),
                                 "unattributed": Decimal("0.05")})
        self.assertEqual(today, Decimal("0.35"))

    def test_a_bucket_before_the_month_is_left_out(self):
        month, today = cost.totals([[bucket(datetime(2026, 11, 30, tzinfo=UTC), result(9))]], SINCE, TODAY)
        self.assertEqual((month, today), ({}, Decimal(0)))

    def test_no_costs(self):
        self.assertEqual(cost.totals([[bucket(SINCE)]], SINCE, TODAY), ({}, Decimal(0)))

    def test_another_currency_or_a_bad_amount_fails(self):
        for bad in (result(1, currency="eur"), result("NaN"), result("lots"), {"line_item": "x"}):
            with self.assertRaises((ValueError, ArithmeticError, KeyError)):
                cost.totals([[bucket(SINCE, bad)]], SINCE, TODAY)


class Render(unittest.TestCase):
    def test_three_gauges_and_a_line_item_label(self):
        text = cost.render({"gpt-realtime-2.1, audio input": Decimal("1.50"), 'odd "name"\\': Decimal("0.000001")},
                           Decimal("0.25"), 1797724800.9)
        self.assertEqual(metrics(text), {
            'tnwks_openai_cost_month_usd{line_item="gpt-realtime-2.1, audio input"}': "1.50",
            'tnwks_openai_cost_month_usd{line_item="odd \\"name\\"\\\\"}': "0.000001",
            "tnwks_openai_cost_today_usd": "0.25",
            "tnwks_openai_cost_collected_timestamp_seconds": "1797724800",
        })
        self.assertIn("# TYPE tnwks_openai_cost_month_usd gauge\n", text)

    def test_no_line_items_still_reports_today_and_the_collection(self):
        self.assertEqual(metrics(cost.render({}, Decimal(0), 1797724800)), {
            "tnwks_openai_cost_today_usd": "0",
            "tnwks_openai_cost_collected_timestamp_seconds": "1797724800",
        })

    def test_line_items_past_the_top_are_other(self):
        month = {f"item {n:02}": Decimal(n) for n in range(1, 26)}
        kept = cost.bounded(month)
        self.assertEqual(len(kept), cost.TOP_LINE_ITEMS + 1)
        self.assertEqual(kept["other"], sum(Decimal(n) for n in range(1, 6)))
        self.assertNotIn("item 05", kept)
        self.assertEqual(sum(kept.values()), sum(month.values()))


class Main(unittest.TestCase):
    ENV: ClassVar[dict[str, str]] = {"OPENAI_ADMIN_KEY": KEY, "PUSHGATEWAY_URL": "http://pushgateway.invalid:9091"}

    def main(self, urlopen, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or self.ENV, clear=True), \
                mock.patch.object(cost, "urlopen", urlopen), contextlib.redirect_stdout(out):
            cost.main()
        return out.getvalue()

    def test_missing_key_fails_clearly(self):
        with self.assertRaises(SystemExit) as raised:
            self.main(mock.Mock(), {**self.ENV, "OPENAI_ADMIN_KEY": ""})
        self.assertIn("OPENAI_ADMIN_KEY", str(raised.exception.code))

    def test_a_403_names_the_missing_scopes_and_nothing_else_of_the_body(self):
        def urlopen(request, timeout=None):
            body = f"No permission. Missing scopes: api.usage.read, api.management.read. Key {KEY}"
            raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(body.encode()))

        for key, hint in (("sk-proj-x", True), ("sk-admin-x", False)):
            with self.subTest(key=key), self.assertRaises(SystemExit) as raised:
                self.main(urlopen, {**self.ENV, "OPENAI_ADMIN_KEY": key})
            message = str(raised.exception.code)
            self.assertIn("Missing scopes: api.usage.read, api.management.read.", message)
            self.assertEqual("isn't an admin key" in message, hint)
            self.assertNotIn(KEY, message)
            self.assertNotIn(key, message)

    def test_http_error_names_the_status_not_the_key_and_pushes_nothing(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(request.get_method())
            if len(calls) == 2:
                raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(KEY.encode()))
            return io.BytesIO(json.dumps({"data": [], "has_more": True, "next_page": "p2"}).encode())

        with self.assertRaises(SystemExit) as raised:
            self.main(urlopen)
        self.assertIn("HTTP 403", str(raised.exception.code))
        self.assertNotIn(KEY, str(raised.exception.code))
        self.assertEqual(calls, ["GET", "GET"])

    def test_a_bad_page_pushes_nothing(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(request.get_method())
            return io.BytesIO(b"not json")

        with self.assertRaises(SystemExit) as raised:
            self.main(urlopen)
        self.assertIn("JSONDecodeError", str(raised.exception.code))
        self.assertEqual(calls, ["GET"])

    def test_an_unreachable_api_pushes_nothing(self):
        def urlopen(request, timeout):
            self.assertEqual(request.get_method(), "GET")
            raise URLError("down")

        with self.assertRaises(SystemExit):
            self.main(urlopen)

    def test_puts_the_snapshot_without_printing_the_key_or_figures(self):
        now = datetime.now(UTC)
        pushed = []

        def urlopen(request, timeout):
            if request.get_method() == "PUT":
                pushed.append((request.full_url, request.data.decode()))
                return io.BytesIO(b"")
            self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
            page = {"data": [bucket(cost.day_start(now), result(1.25), result(0.5, "gpt-4.1, input"))],
                    "has_more": False, "next_page": None}
            return io.BytesIO(json.dumps(page).encode())

        out = self.main(urlopen)
        self.assertEqual(pushed[0][0], "http://pushgateway.invalid:9091/metrics/job/openai_cost")
        values = metrics(pushed[0][1])
        self.assertEqual(values['tnwks_openai_cost_month_usd{line_item="gpt-realtime-2.1, audio input"}'], "1.25")
        self.assertEqual(values["tnwks_openai_cost_today_usd"], "1.75")
        self.assertIn("2 line items", out)
        self.assertNotIn(KEY, out)
        self.assertNotIn("1.75", out)


if __name__ == "__main__":
    unittest.main()
