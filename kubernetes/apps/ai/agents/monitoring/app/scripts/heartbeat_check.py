"""Daily check of the scheduled turn (heartbeat) of each personal agent.

The heartbeat runs once a day in its own session and writes a trace to Tempo
through the collector. From OpenClaw 2026.11.10 it is an automation job
("Proactive check (main)"), and its run has `openclaw.trigger=cron`; before,
it had `openclaw.trigger=heartbeat`. From OpenClaw 2026.12.12 the config key
of the heartbeat is retired: the doctor kept the heartbeat as an ordinary
automation job in the state of the gateway, and its run still has
`openclaw.trigger=cron`. The run span names no job, and other
automations run with the same trigger, so the run must also be followed by the
one command of the heartbeat: a completed `openclaw.exec` in the sandbox. The
product writes each `openclaw.exec` as a trace of its own, not under its run,
so a run and a command are matched by time: the command starts within
RUN_SECONDS after the run. For each service in SERVICES, this asks Tempo for
the completed runs of either trigger in the last WINDOW_HOURS, newest first,
and for each one whether such a command follows it. On infra the heartbeat is
the automation "Sandbox heartbeat" of its gateway (05:00 UTC), which runs
`echo sandbox-heartbeat-ok` in the sandbox. It prints one line for each service:

    heartbeat-check result=ok service=<name> last=<time of the newest run>
    heartbeat-check result=missing service=<name>
    heartbeat-check result=error service=<name> error=<what failed>

or, with an empty SERVICES, one line `heartbeat-check result=ok services=0`,
and exits 1 when a service is missing or Tempo could not answer, which fails
its Job. A missing run or an error is asked again ATTEMPTS times in all,
WAIT_SECONDS apart, before it counts: one short break of Tempo must not fail
the day's check. It reads span names and a few attributes only, never a span's
text.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

TEMPO = os.environ.get("TEMPO_URL", "http://tempo.monitoring.svc.cluster.local:3200")
SERVICES = [s.strip() for s in os.environ.get("SERVICES", "").split(",") if s.strip()]
WINDOW_HOURS = int(os.environ.get("WINDOW_HOURS", "26"))
ATTEMPTS = int(os.environ.get("ATTEMPTS", "3"))
WAIT_SECONDS = int(os.environ.get("WAIT_SECONDS", "60"))
TIMEOUT_SECONDS = 30
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "600"))
ERRORS = (urllib.error.URLError, TimeoutError, ValueError, KeyError)


def run_query(service: str) -> str:
    return (
        f'{{resource.service.name="{service}" && name="openclaw.run"'
        ' && span.openclaw.trigger=~"heartbeat|cron" && span.openclaw.outcome="completed"}'
    )


def exec_query(service: str) -> str:
    return (
        f'{{resource.service.name="{service}" && name="openclaw.exec"'
        ' && span.openclaw.exec.target="sandbox" && span.openclaw.outcome="completed"}'
    )


def search(q: str, start: int, end: int, limit: int) -> list[int]:
    """The starts (Unix seconds) of the traces that match, newest first."""
    params = urllib.parse.urlencode({"q": q, "start": start, "end": end, "limit": limit})
    with urllib.request.urlopen(f"{TEMPO}/api/search?{params}", timeout=TIMEOUT_SECONDS) as answer:
        body = json.load(answer)
    starts = [int(t["startTimeUnixNano"]) // 1_000_000_000 for t in body.get("traces") or []]
    return sorted(starts, reverse=True)


def newest_run(service: str, now: int, find=None) -> int | None:
    """The start (Unix seconds) of the newest completed heartbeat, or None: a
    completed run of either trigger that a completed sandbox command follows
    within RUN_SECONDS. The product writes each openclaw.exec as a trace of
    its own, not under its run, so the two are matched by time."""
    find = find or search
    for start in find(run_query(service), now - WINDOW_HOURS * 3600, now, 50):
        if find(exec_query(service), start, start + RUN_SECONDS, 1):
            return start
    return None


def check(service: str, now: int, ask=None, wait=None) -> str:
    """The result line of one service, after up to ATTEMPTS tries."""
    ask = ask or newest_run
    wait = wait or time.sleep
    line = ""
    for attempt in range(1, ATTEMPTS + 1):
        if attempt > 1:
            wait(WAIT_SECONDS)
        try:
            last = ask(service, now)
        except ERRORS as error:
            line = f"heartbeat-check result=error service={service} error={type(error).__name__}"
        else:
            if last is not None:
                when = datetime.fromtimestamp(last, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                return f"heartbeat-check result=ok service={service} last={when} attempt={attempt}"
            line = f"heartbeat-check result=missing service={service} window_hours={WINDOW_HOURS}"
        if attempt < ATTEMPTS:
            print(f"heartbeat-check retry service={service} attempt={attempt}", flush=True)
    return f"{line} attempts={ATTEMPTS}"


def main() -> int:
    if not SERVICES:
        # No agent with a heartbeat in the list yet: nothing to ask.
        print("heartbeat-check result=ok services=0")
        return 0
    now = int(time.time())
    failed = False
    for service in SERVICES:
        line = check(service, now)
        print(line)
        failed = failed or " result=ok " not in line
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
