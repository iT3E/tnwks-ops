#!/usr/bin/env python3
"""Publish this month's Terraform Cloud run count without logging run data.

    python3 -I .github/scripts/terraform-cloud-runs.py

Environment: TF_API_TOKEN, TFC_ORGANIZATION, TFC_RUN_LIMIT, PUSHGATEWAY_URL.

Counts the runs of every kind and status created in the organization since
00:00 UTC on the 1st of this month (docs/operations/ci.md#terraform-cloud-runs)
and PUTs the count, its plan-only share, the limit and the collection time to
the Pushgateway group terraform_cloud_runs. Reading the API is not a run.
"""

import json
import os
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

API = "https://app.terraform.io/api/v2"
PAGE_SIZE = 100
# 2,000 runs: far past any monthly cap. More means a paging bug, not a count.
MAX_PAGES = 20


def month_start(now):
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def created(run):
    value = datetime.fromisoformat(run["attributes"]["created-at"].replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Expected a created-at with a time zone.")
    return value


def count(pages, since):
    """(runs, plan-only runs) created at or after since.

    The API lists runs newest first. A page whose first run is older than its
    last breaks that, and the count fails rather than miss runs. Paging stops
    at the first page with no run of this month, not at the first older run, so
    runs out of order within a page still count.
    """
    runs = plan_only = 0
    for page in pages:
        if page and created(page[0]) < created(page[-1]):
            raise ValueError("Terraform Cloud didn't list the runs newest first.")
        recent = [run for run in page if created(run) >= since]
        if not recent:
            break
        runs += len(recent)
        plan_only += sum(1 for run in recent if run["attributes"].get("plan-only") is True)
    return runs, plan_only


def get(url, token):
    request = Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/vnd.api+json",
    })
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def pages(organization, token, fetch=get):
    """Each page of the organization's runs, newest first."""
    base = f"{API}/organizations/{quote(organization, safe='')}/runs"
    for number in range(1, MAX_PAGES + 1):
        document = fetch(f"{base}?{urlencode({'page[number]': number, 'page[size]': PAGE_SIZE})}", token)
        yield document["data"]
        if not (document.get("meta") or {}).get("pagination", {}).get("next-page"):
            return
    raise ValueError(f"More than {MAX_PAGES} pages of runs this month.")


def render(runs, plan_only, limit, collected_at):
    values = {
        "month": runs,
        "month_plan_only": plan_only,
        "limit": limit,
        "collected_timestamp_seconds": int(collected_at),
    }
    return "".join(
        f"# TYPE tnwks_terraform_cloud_runs_{name} gauge\ntnwks_terraform_cloud_runs_{name} {value}\n"
        for name, value in values.items()
    )


def main():
    organization = os.environ["TFC_ORGANIZATION"]
    try:
        limit = int(os.environ["TFC_RUN_LIMIT"])
    except ValueError:
        limit = 0
    if limit <= 0:
        raise SystemExit("TFC_RUN_LIMIT must be a positive integer.")
    token = os.environ.get("TF_API_TOKEN", "")
    if not token:
        raise SystemExit("TF_API_TOKEN is empty: the secret isn't available to this run.")

    collected_at = time.time()
    since = month_start(datetime.fromtimestamp(collected_at, timezone.utc))
    try:
        runs, plan_only = count(pages(organization, token), since)
    except HTTPError as error:
        # The status only: the body could quote the request.
        raise SystemExit(
            f"Terraform Cloud returned HTTP {error.code} for the runs of {organization}. "
            "401: the token is invalid or expired; 403 or 404: it can't list the "
            "organization's runs (it needs read access to the workspaces)."
        ) from None
    except (KeyError, ValueError, TypeError, AttributeError, URLError, TimeoutError, OSError) as error:
        detail = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else type(error).__name__
        raise SystemExit(f"Could not count the Terraform Cloud runs ({detail}).") from None

    request = Request(
        f'{os.environ["PUSHGATEWAY_URL"]}/metrics/job/terraform_cloud_runs',
        data=render(runs, plan_only, limit, collected_at).encode(),
        method="PUT",
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )
    try:
        with urlopen(request, timeout=30):
            pass
    except (URLError, TimeoutError):
        raise SystemExit("Could not publish the Terraform Cloud run count.") from None
    print(f"Published the Terraform Cloud run count: {runs} of {limit} this month ({plan_only} plan-only).")


if __name__ == "__main__":
    main()
