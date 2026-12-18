"""The heartbeat check asks Tempo again before a missing run or an error counts.

kubernetes/apps/ai/agents/monitoring/app/scripts/heartbeat_check.py runs once
a day; one short break of Tempo at that time must not fail the day's check.
"""

import importlib.util
import json
import urllib.error
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "kubernetes/apps/ai/agents/monitoring/app/scripts/heartbeat_check.py"
NOW = 1_800_000_000
LAST = NOW - 5 * 3600


@pytest.fixture
def check():
    spec = importlib.util.spec_from_file_location("heartbeat_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def answers(*replies):
    """An ask() that gives each reply in turn; an exception is raised."""
    calls = iter(replies)

    def ask(service, now):
        reply = next(calls)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return ask


def test_an_error_then_a_run_is_ok_after_one_wait(check):
    waits = []
    line = check.check("svc", NOW, ask=answers(urllib.error.URLError("down"), LAST), wait=waits.append)
    assert line.startswith("heartbeat-check result=ok service=svc last=")
    assert line.endswith(" attempt=2")
    assert waits == [check.WAIT_SECONDS]


def test_a_run_on_the_first_try_does_not_wait(check):
    waits = []
    line = check.check("svc", NOW, ask=answers(LAST), wait=waits.append)
    assert " result=ok " in line
    assert waits == []


def test_missing_on_each_try_is_missing(check):
    waits = []
    line = check.check("svc", NOW, ask=answers(None, None, None), wait=waits.append)
    assert line == f"heartbeat-check result=missing service=svc window_hours={check.WINDOW_HOURS} attempts=3"
    assert waits == [check.WAIT_SECONDS] * 2


def test_a_missing_run_that_comes_later_is_ok(check):
    line = check.check("svc", NOW, ask=answers(None, None, LAST), wait=lambda _: None)
    assert line.endswith(" attempt=3")
    assert " result=ok " in line


def test_an_error_on_each_try_is_an_error(check):
    line = check.check("svc", NOW, ask=answers(TimeoutError(), ValueError(), urllib.error.URLError("x")),
                       wait=lambda _: None)
    assert line == "heartbeat-check result=error service=svc error=URLError attempts=3"


def test_a_run_counts_when_a_sandbox_command_follows_it_in_time(check):
    """The product writes each openclaw.exec as a trace of its own, so a run
    and its command are matched by time, newest run first."""
    asked = []

    def find(q, start, end, limit):
        asked.append((q, start, end, limit))
        if 'name="openclaw.run"' in q:
            return [LAST, LAST - 3600]
        # Only the older run has a command within RUN_SECONDS.
        return [LAST - 3600 + 3] if start == LAST - 3600 else []

    assert check.newest_run("openclaw-agents-infra", NOW, find) == LAST - 3600
    assert asked[0][1:] == (NOW - check.WINDOW_HOURS * 3600, NOW, 50)
    assert asked[1][1:] == (LAST, LAST + check.RUN_SECONDS, 1)
    assert all('resource.service.name="openclaw-agents-infra"' in q for q, *_ in asked)
    assert 'span.openclaw.exec.target="sandbox"' in asked[1][0]


def test_a_run_with_no_command_after_it_is_missing(check):
    def find(q, start, end, limit):
        return [LAST] if 'name="openclaw.run"' in q else []

    assert check.newest_run("openclaw-agents-infra", NOW, find) is None


def test_main_fails_when_one_service_is_missing(check, monkeypatch, capsys):
    monkeypatch.setattr(check, "SERVICES", ["a", "b"])
    monkeypatch.setattr(check, "newest_run", answers(LAST, None, None, None))
    monkeypatch.setattr(check.time, "sleep", lambda _: None)
    assert check.main() == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("heartbeat-check result=ok service=a ")
    assert out[-1].startswith("heartbeat-check result=missing service=b ")


def test_main_is_ok_with_no_service(check, monkeypatch, capsys):
    monkeypatch.setattr(check, "SERVICES", [])
    assert check.main() == 0
    assert capsys.readouterr().out.splitlines() == ["heartbeat-check result=ok services=0"]


# The gateways with the daily check of the platform. It is an automation job
# in the state of the gateway, not in git: the doctor of OpenClaw 2026.12.12
# made it from the retired config key agents.defaults.heartbeat, which the
# doctor steps of these two gateways added (2026-12-16). So this list names
# them; a new gateway joins after its job exists.
HEARTBEAT_GATEWAYS = {"infra", "household"}


def test_services_are_the_running_agents_with_a_heartbeat():
    """SERVICES names each personal agent whose pod runs (replicas 1) and whose
    gateway has the daily check of the platform (HEARTBEAT_GATEWAYS), by its
    service name, and nothing else. The list grows after the first heartbeat
    of a new agent is in Tempo (the comment of heartbeat-check.yaml); this test
    then holds it."""
    agents = ROOT / "kubernetes/apps/ai/agents"
    running = set()
    for config in sorted(agents.glob("*/agent/config/openclaw.json")):
        deployment = config.parents[1] / "app/deployment.yaml"
        docs = [d for d in yaml.safe_load_all(deployment.read_text()) if d and d["kind"] == "Deployment"]
        c = json.loads(config.read_text())
        assert "heartbeat" not in c["agents"]["defaults"], f"{config}: the gateway refuses the retired key"
        (doctor,) = [i for i in docs[0]["spec"]["template"]["spec"]["initContainers"] if i["name"] == "doctor"]
        assert "heartbeat" not in " ".join(doctor["command"]), f"{deployment}: the retired key"
        heartbeat = config.parts[-4] in HEARTBEAT_GATEWAYS
        # During the move of the finance agent into the household (runbook),
        # the household is at zero from step 7 to step 9 while its
        # move/ks.yaml is listed. A last heartbeat less than a day old is
        # inside WINDOW_HOURS, so its service stays as it was. The old
        # finance agent is out of the list since step 13.
        name = config.parts[-4]
        moving = name == "household" and "  - ./move/ks.yaml" in (
            agents / name / "kustomization.yaml").read_text()
        if (docs[0]["spec"]["replicas"] >= 1 or moving) and heartbeat:
            running.add(c["diagnostics"]["otel"]["serviceName"])
    gateways = {c.parts[-4] for c in agents.glob("*/agent/config/openclaw.json")}
    assert gateways >= HEARTBEAT_GATEWAYS
    cron = yaml.safe_load((ROOT / "kubernetes/apps/ai/agents/monitoring/app/heartbeat-check.yaml").read_text())
    (job,) = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    services = [s for s in {e["name"]: e["value"] for e in job["env"]}["SERVICES"].split(",") if s]
    assert len(services) == len(set(services))
    # The pilot agent is stopped (replicas 0). The household agent runs on
    # the test bots, but its service name (openclaw-agents-household) joins
    # SERVICES at task 3.8 of the plan of effort 0007, after its first
    # heartbeat is in Tempo: before that, the check would fail on it. The
    # infra agent runs from task 5.7 of that plan; its service name joins
    # SERVICES after its first heartbeat is in Tempo too.
    # The main agent runs no pod since phase 3 of effort 0007, and the old
    # finance agent none since step 13 of the move of the finance agent into
    # the household. Infra joined on 2026-12-17 with its automation "Sandbox
    # heartbeat"; the household has no scheduled job that runs a sandbox
    # command yet.
    not_yet = {"openclaw-agents-household"}
    assert not_yet <= running
    assert set(services) == running - not_yet
