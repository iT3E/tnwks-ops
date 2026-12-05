"""Tests for .github/scripts/terraform-cloud-runs.py.

    python3 -m unittest discover -s .github/scripts -p 'test_terraform_cloud_runs.py' -v
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("terraform_cloud_runs", HERE / "terraform-cloud-runs.py")
runs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runs)

SINCE = datetime(2026, 12, 1, tzinfo=timezone.utc)
TOKEN = "secret-token-value"


def run(created, plan_only=False):
    return {"attributes": {"created-at": created, "plan-only": plan_only}}


def metrics(text: str) -> dict[str, str]:
    return dict(line.split(" ", 1) for line in text.splitlines() if line and not line.startswith("#"))


class MonthStart(unittest.TestCase):
    def test_first_of_the_month_utc(self):
        self.assertEqual(runs.month_start(datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc)), SINCE)


class Count(unittest.TestCase):
    def test_counts_this_month_and_plan_only(self):
        page = [run("2026-12-05T10:00:00.000Z", True), run("2026-12-01T00:00:00.000Z"),
                run("2026-11-30T23:59:59.999Z")]
        self.assertEqual(runs.count([page], SINCE), (2, 1))

    def test_pages_on_until_a_page_has_no_run_of_this_month(self):
        fetched = []

        def pages():
            for page in ([run("2026-12-04T00:00:00Z")], [run("2026-12-02T00:00:00Z"), run("2026-11-29T00:00:00Z")],
                         [run("2026-11-20T00:00:00Z")], [run("2026-11-10T00:00:00Z")]):
                fetched.append(page)
                yield page

        self.assertEqual(runs.count(pages(), SINCE), (2, 0))
        self.assertEqual(len(fetched), 3)

    def test_out_of_order_within_a_page_still_counts(self):
        page = [run("2026-12-03T00:00:00Z"), run("2026-11-30T00:00:00Z"), run("2026-12-02T00:00:00Z"),
                run("2026-11-01T00:00:00Z")]
        self.assertEqual(runs.count([page], SINCE), (2, 0))

    def test_oldest_first_fails_rather_than_count_nothing(self):
        page = [run("2025-12-06T00:00:00Z"), run("2026-12-04T00:00:00Z")]
        with self.assertRaises(ValueError):
            runs.count([page], SINCE)

    def test_no_runs(self):
        self.assertEqual(runs.count([[]], SINCE), (0, 0))

    def test_created_at_without_a_zone_fails(self):
        with self.assertRaises(ValueError):
            runs.count([[run("2026-12-04T00:00:00")]], SINCE)


class Pages(unittest.TestCase):
    def test_follows_next_page_and_sends_the_token_to_the_fetcher_only(self):
        urls = []

        def fetch(url, token):
            self.assertEqual(token, TOKEN)
            urls.append(url)
            number = len(urls)
            return {"data": [run("2026-12-04T00:00:00Z")],
                    "meta": {"pagination": {"next-page": number + 1 if number < 3 else None}}}

        self.assertEqual(len(list(runs.pages("tnwks-ops", TOKEN, fetch))), 3)
        self.assertTrue(urls[0].startswith("https://app.terraform.io/api/v2/organizations/tnwks-ops/runs?"))
        self.assertIn("page%5Bnumber%5D=3", urls[2])
        self.assertIn("page%5Bsize%5D=100", urls[0])
        self.assertNotIn(TOKEN, "".join(urls))

    def test_too_many_pages_fails(self):
        def fetch(url, token):
            return {"data": [run("2026-12-04T00:00:00Z")], "meta": {"pagination": {"next-page": 2}}}

        with self.assertRaises(ValueError):
            runs.count(runs.pages("tnwks-ops", TOKEN, fetch), SINCE)


class Render(unittest.TestCase):
    def test_four_gauges_without_labels(self):
        self.assertEqual(metrics(runs.render(41, 30, 50, 1796515200.7)), {
            "tnwks_terraform_cloud_runs_month": "41",
            "tnwks_terraform_cloud_runs_month_plan_only": "30",
            "tnwks_terraform_cloud_runs_limit": "50",
            "tnwks_terraform_cloud_runs_collected_timestamp_seconds": "1796515200",
        })


class Main(unittest.TestCase):
    ENV = {"TF_API_TOKEN": TOKEN, "TFC_ORGANIZATION": "tnwks-ops", "TFC_RUN_LIMIT": "50",
           "PUSHGATEWAY_URL": "http://pushgateway.invalid:9091"}

    def main(self, urlopen, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or self.ENV, clear=True), \
                mock.patch.object(runs, "urlopen", urlopen), contextlib.redirect_stdout(out):
            runs.main()
        return out.getvalue()

    def test_http_error_names_the_status_not_the_token(self):
        def urlopen(request, timeout):
            raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(TOKEN.encode()))

        with self.assertRaises(SystemExit) as raised:
            self.main(urlopen)
        self.assertIn("HTTP 403", str(raised.exception.code))
        self.assertNotIn(TOKEN, str(raised.exception.code))

    def test_missing_token_fails_clearly(self):
        with self.assertRaises(SystemExit) as raised:
            self.main(mock.Mock(), {**self.ENV, "TF_API_TOKEN": ""})
        self.assertIn("TF_API_TOKEN", str(raised.exception.code))

    def test_bad_limit_fails(self):
        for limit in ("0", "fifty"):
            with self.assertRaises(SystemExit):
                self.main(mock.Mock(), {**self.ENV, "TFC_RUN_LIMIT": limit})

    def test_puts_the_snapshot(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        pushed = []

        class Response(io.BytesIO):
            pass

        def urlopen(request, timeout):
            if request.get_method() == "PUT":
                pushed.append((request.full_url, request.data.decode()))
                return Response(b"")
            self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")
            return Response(b'{"data": [{"attributes": {"created-at": "%s", "plan-only": true}}], "meta": {"pagination": {"next-page": null}}}' % now.encode())

        out = self.main(urlopen)
        self.assertEqual(pushed[0][0], "http://pushgateway.invalid:9091/metrics/job/terraform_cloud_runs")
        values = metrics(pushed[0][1])
        self.assertEqual((values["tnwks_terraform_cloud_runs_month"], values["tnwks_terraform_cloud_runs_month_plan_only"],
                          values["tnwks_terraform_cloud_runs_limit"]), ("1", "1", "50"))
        self.assertIn("1 of 50", out)
        self.assertNotIn(TOKEN, out)


if __name__ == "__main__":
    unittest.main()
