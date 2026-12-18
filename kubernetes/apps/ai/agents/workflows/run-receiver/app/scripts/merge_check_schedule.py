"""The schedule of the merge check (docs/apps/merge-check.md).

One call of the run receiver for each slot of 5 minutes: POST /runs with the
agent merge-check and the input {"repos": [...]}, and a wait for the answer.
The key names the slot (merge-check-<UTC time, floored to 5 minutes>), so a
second start in the same slot gets the same run and never a second one. A
call with no answer (a lost connection, or a 503 of the receiver) is made
again with the same key, 3 times at most. A failed run is not tried again
here: the next slot is the next try.

Environment:
    RUN_RECEIVER_TOKEN        the token of the callers (Secret run-receiver-secret)
    RUN_RECEIVER_URL          default http://run-receiver.agents-workflows.svc.cluster.local:8080
    MERGE_CHECK_REPOSITORIES  the repositories, comma separated (default iT3E/tnwks-ops)
    WAIT_SECONDS              the longest wait for one answer, default 2520

Output: one result line, "merge-check-schedule result=ok key=<key> heads=<n>"
and then one line for each head ("<repo>#<n> <sha7>: <result>", never the
reason, which can quote the pull request), or "merge-check-schedule
result=failed key=<key> status=<status>" and the error of the receiver.
Exit 0 when the run succeeded, 1 when it failed, 2 on a config error. The
token is never printed.
"""

import json
import os
import sys
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime

DEFAULT_URL = "http://run-receiver.agents-workflows.svc.cluster.local:8080"
AGENT = "merge-check"
TRIES = 3
PAUSE = 10


def say(text: str) -> None:
    print(text, flush=True)


def slot_key(now: datetime) -> str:
    now = now.astimezone(UTC)
    return f"merge-check-{now:%Y%m%dT%H}{now.minute - now.minute % 5:02d}"


def call(url: str, token: str, body: dict, wait: float) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{url.rstrip('/')}/runs",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=wait) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            answer = json.loads(e.read() or b"{}")
        except ValueError:
            answer = {}
        return e.code, answer if isinstance(answer, dict) else {}


def head_line(line: str) -> str:
    """<repo>#<n> <sha7>: <result>, with no reason."""
    return ": ".join(str(line).split(": ")[:2])


def main(environ=None, now=None, pause=PAUSE) -> int:
    env = os.environ if environ is None else environ
    token = env.get("RUN_RECEIVER_TOKEN", "")
    repos = [
        r.strip()
        for r in env.get("MERGE_CHECK_REPOSITORIES", "iT3E/tnwks-ops").split(",")
        if r.strip()
    ]
    try:
        wait = float(env.get("WAIT_SECONDS", "2520"))
    except ValueError:
        wait = 0
    if len(token) < 32 or not repos or wait <= 0:
        say("merge-check-schedule result=failed step=config")
        return 2
    url = env.get("RUN_RECEIVER_URL", DEFAULT_URL)
    key = slot_key(now or datetime.now(UTC))
    body = {"agent": AGENT, "input": {"repos": repos}, "key": key, "wait": True}
    status, answer = 0, {}
    for attempt in range(1, TRIES + 1):
        try:
            status, answer = call(url, token, body, wait)
        except (OSError, ValueError) as e:
            status, answer = 0, {"error": type(e).__name__}
        if status not in (0, 503):
            break
        if attempt < TRIES:
            threading.Event().wait(pause)
    run = answer.get("status", "")
    if status == 200 and run == "succeeded":
        output = answer.get("output") or {}
        lines = output.get("lines") or []
        say(f"merge-check-schedule result=ok key={key} heads={len(lines)}")
        for line in lines:
            say(head_line(line))
        return 0
    state = run or status or "no-answer"
    say(f"merge-check-schedule result=failed key={key} status={state} code={status}")
    if answer.get("error"):
        say(f"error: {str(answer['error'])[:2000]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
