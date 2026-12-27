"""The egress check of the Mealie server of the household (tnwks-coe effort
0021, task 4.2 and ADR-094). It runs in a pod with the name label of the
server and no token, so the policy of the server (networkpolicy.yaml) applies
to it, and it shows what a taken server pod could reach:

- Mealie on port 9000 under /api/: an answer;
- another path of Mealie: refused by the L7 rule;
- another address: a time out;
- another DNS name: refused by the DNS rule.

And it reads the explore routes of the group and household without a login.
Mealie answers 404 there while the group is private, also for a recipe or a
cookbook set public; any other answer fails the run. Mealie gives the same
404 for a slug that does not exist, so the gateway probe holds the two slugs
to those of the user of the server (platform_checks.py, mealie_household).

One JSON line per row; a row that differs makes the Job fail
(AgentPlatformCronJobFailed). No row prints a slug or an answer of Mealie.
Standard library only.
"""

import json
import os
import re
import socket
import sys
import urllib.error
import urllib.request

MEALIE = "http://mealie.production.svc.cluster.local:9000"
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")


def fetch(path: str) -> tuple[str, bytes]:
    """The outcome of a GET without a login, and its body."""
    try:
        with urllib.request.urlopen(MEALIE + path, timeout=15) as r:
            return f"HTTP {r.status}", r.read(1_000_000)
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}", b""
    except OSError as e:
        return f"failed: {type(e).__name__}", b""


def default_group(body: bytes) -> str:
    """/api/app/about names the default group only while it is public."""
    try:
        return "private" if json.loads(body)["defaultGroupSlug"] is None else "public"
    except (ValueError, KeyError, TypeError):
        return "failed: no field defaultGroupSlug"


def reach(host: str, port: int) -> str:
    try:
        socket.create_connection((host, port), timeout=5).close()
        return "connected"
    except TimeoutError:
        return "blocked: TimeoutError"
    except OSError as e:
        return f"refused: {type(e).__name__}"


def resolve(name: str) -> str:
    try:
        socket.getaddrinfo(name, 443)
        return "resolved"
    except socket.gaierror as e:
        return f"refused: {e.errno}"


def explore(group: str, household: str) -> list[tuple[str, str]]:
    """The explore routes, each with a name that holds no slug."""
    base = f"/api/explore/groups/{group}"
    return [("recipes of the group", f"{base}/recipes"),
            ("cookbooks of the group", f"{base}/cookbooks"),
            ("households of the group", f"{base}/households"),
            ("the household", f"{base}/households/{household}")]


def main() -> int:
    failures = 0

    def report(target: str, expected: str, got: str) -> None:
        nonlocal failures
        ok = got.startswith(expected)
        failures += not ok
        print(json.dumps({"check": "mealie-mcp-egress", "target": target, "expected": expected,
                          "got": got, "ok": ok}), flush=True)

    status, body = fetch("/api/app/about")
    report("Mealie: /api/app/about", "HTTP 200", status)
    report("Mealie: the default group", "private", default_group(body))
    report("Mealie: a path outside /api/", "HTTP 403", fetch("/")[0])
    group, household = os.environ.get("GROUP_SLUG", ""), os.environ.get("HOUSEHOLD_SLUG", "")
    if SLUG.fullmatch(group) and SLUG.fullmatch(household):
        for name, path in explore(group, household):
            report(f"Mealie without a login: {name}", "HTTP 404", fetch(path)[0])
    else:
        report("the slugs of the Secret", "two slugs", "failed: empty, or not a slug")
    # An address outside the cluster, by its number: the policy has no rule for it.
    report("1.1.1.1:443", "blocked: TimeoutError", reach("1.1.1.1", 443))
    report("DNS name that the rule does not name", "refused", resolve("example.com"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
