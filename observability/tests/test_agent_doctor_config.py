"""The doctor step of each gateway reads its config (OpenClaw 2026.12.12).

OpenClaw 2026.12.12 retired the config key agents.defaults.heartbeat. The
doctor steps of the infra and household gateways added that key to their copy
of the config, so their doctor logged "Config unavailable" and "Unrecognized
key" and used the default settings (live log of infra, 2026-12-16 09:49 UTC).
The doctor of that release kept the daily check of the platform as an
automation job in the state of each gateway, and the steps add the key no
more.

These tests pin that no pod adds the key again, and run the doctor of the
pinned image with the rendered doctor step of each gateway on its config: the
doctor must read the config and finish. A control run puts the retired key
back into the same config, as the steps did, and must show the refusal, so
the lab proves that it sees the fault. The lab needs Docker: without it, it
is skipped, except in CI, where it fails.
"""

import functools
import json
import os
import re
import shlex
import subprocess
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml
from test_agent_rollout import kustomize
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
FIXTURE = ROOT / "observability/tests/automations-lab/app/deployment.yaml"
GATEWAYS = ["infra", "household"]
CONFIGS = ["openclaw.json", "openclaw-port.json"]
# The key as the doctor steps added it, for the control run.
RETIRED = {
    "every": "24h", "target": "none", "isolatedSession": True, "lightContext": True,
    "prompt": ("This is the daily scheduled check of the platform. Run the shell command "
               "`date -u` one time, then reply with its output and nothing else."),
}
# The doctor prints these when it can not use its config, or when it stops.
REFUSALS = ["Config unavailable", "Unrecognized key", "Config repairs pending", "Doctor blocked"]
# A lab artifact (test_infra_native_browser_port.py): in docker the doctor ends its
# work but stays alive, and the product ends it with exit 143 after 10 s. The
# doctor of the pod exits 0.
SETTLED = "command settled but the process is still alive"
PLACEHOLDER_DSN = "postgresql://placeholder@127.0.0.1:1/placeholder"
UI_USER = re.compile(r"OPENCLAW_UI_(ALLOW_USER|ADULT\d)")
CHAT = re.compile(r"TELEGRAM_(ALLOW_FROM|ADULT(\d))")
KEEP = (*REFUSALS, "Doctor complete", "Doctor stopped", SETTLED, "heartbeat", "Heartbeat",
        "Config warnings", "-exit=")


def config(agent: str, name: str) -> dict:
    return json.loads((AGENTS / agent / "agent/config" / name).read_text())


def on_sqlite(agent: str, name: str) -> bool:
    families = config(agent, name).get("database", {}).get("families", {})
    return all(f.get("engine") != "postgres" for f in families.values())


# Each config of a gateway whose stores stay on SQLite. A config with a family
# on PostgreSQL needs its database: the phase 4 lab of infra
# (test_infra_native_browser_port.py) runs the doctor on it after the port.
CASES = [(a, n) for a in GATEWAYS for n in CONFIGS
         if (AGENTS / a / "agent/config" / n).is_file() and on_sqlite(a, n)]
# The control run of each gateway uses its first case.
CONTROL = {a: n for a, n in reversed(CASES)}


@functools.cache
def doctor_step(agent: str) -> dict:
    """The doctor init container of the gateway pod as kustomize renders it."""
    out = subprocess.run([*kustomize(), "--load-restrictor=LoadRestrictionsNone",
                          str(AGENTS / agent / "agent/app")],
                         capture_output=True, text=True, timeout=180, check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    (deployment,) = [d for d in yaml.safe_load_all(out.stdout)
                     if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    (step,) = [c for c in deployment["spec"]["template"]["spec"]["initContainers"]
               if c["name"] == "doctor"]
    return step


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_rendered_doctor_step_adds_no_heartbeat_key(agent):
    assert "heartbeat" not in " ".join(doctor_step(agent)["command"])


def test_no_pod_and_no_config_carries_the_retired_key():
    for path in sorted(AGENTS.glob("*/agent/app/deployment.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if not doc or doc.get("kind") != "Deployment":
                continue
            spec = doc["spec"]["template"]["spec"]
            for c in spec.get("initContainers", []) + spec["containers"]:
                command = json.dumps([*c.get("command", []), *c.get("args", [])])
                assert "defaults.heartbeat" not in command, (path, c["name"])
    assert "defaults.heartbeat" not in FIXTURE.read_text()
    for path in sorted(AGENTS.glob("*/agent/config/*.json")):
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            assert "heartbeat" not in data.get("agents", {}).get("defaults", {}), path


def test_each_gateway_has_a_config_that_the_lab_runs():
    assert set(CONTROL) == set(GATEWAYS), CASES


def value(name: str) -> str:
    """A placeholder of the right form for an env var that a config names."""
    if "DSN" in name:
        return PLACEHOLDER_DSN
    if name.endswith("_CIDR"):
        return "192.0.2.0/24"
    if name.endswith("_ORIGIN"):
        return f"https://{name.lower().replace('_', '-')}.example.invalid"
    if user := UI_USER.fullmatch(name):
        return f"{user[1].lower().replace('_', '-')}@example.invalid"
    if chat := CHAT.fullmatch(name):
        return str(123456 + int(chat[2] or 0))
    if name.startswith("TELEGRAM") and "TOKEN" in name:
        return "123456:lab"
    return "lab"


def placeholders(text: str) -> dict[str, str]:
    """A value for each env var that the config names, by ${NAME} or SecretRef."""
    names = set(re.findall(r"\$\{([A-Z0-9_]+)(?::-[^}]*)?\}", text))
    names |= set(re.findall(r'"id":\s*"([A-Z][A-Z0-9_]+)"', text))
    return {n: value(n) for n in sorted(names)}


def config_dir(agent: str, name: str, retired: bool) -> Path:
    """The config volume of the pod: the files of git, the config of the case
    as openclaw.json, and a grant for each user of the UI."""
    source = AGENTS / agent / "agent/config"
    tmp = scratch()
    for path in source.iterdir():
        if path.is_file():
            (tmp / path.name).write_text(path.read_text())
    data = config(agent, name)
    if retired:
        data["agents"]["defaults"]["heartbeat"] = RETIRED
    (tmp / "openclaw.json").write_text(json.dumps(data, indent=2))
    users = [v for k, v in placeholders(json.dumps(data)).items() if UI_USER.fullmatch(k)]
    (tmp / "identity-scopes.json").write_text(json.dumps({u: ["operator.admin"] for u in users}))
    for path in tmp.iterdir():
        path.chmod(0o644)
    tmp.chmod(0o755)
    return tmp


def doctor_args(tool: str, agent: str, name: str, retired: bool) -> list[str]:
    """The rendered doctor step in a container with no network, with only the
    env of the step and the placeholders of the config."""
    step = doctor_step(agent)
    args = [tool, "run", "--rm", "--quiet", "--network", "none", "--user", "1000:1000",
            "--tmpfs", "/home/node/data:uid=1000,gid=1000,mode=0700",
            "--tmpfs", "/tmp:mode=1777",
            "-v", f"{config_dir(agent, name, retired)}:/home/node/config:ro"]
    for e in step.get("env", []):
        if "value" in e:
            args += ["-e", f"{e['name']}={e['value']}"]
    for k, v in placeholders((AGENTS / agent / "agent/config" / name).read_text()).items():
        args += ["-e", f"{k}={v}"]
    image = os.environ.get("RESTORE_TEST_IMAGE", step["image"])
    command = ("mkdir -p -m 0700 /home/node/data/state; "
               f"timeout -k 10 900 {shlex.join(step['command'])}; echo doctor-exit=$?")
    return [*args, "--entrypoint", "sh", image, "-c", command]


def run(args: list[str]) -> str:
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            timeout=1200, check=False)
    return result.stdout + f"\ndocker-exit={result.returncode}\n"


def lines(out: str) -> list[str]:
    """The lines that tell whether the doctor read its config and finished."""
    return [x[:400] for x in out.splitlines() if any(k in x for k in KEEP)][:80]


def cut(out: str) -> str:
    return out[-6000:]


def finished(out: str) -> bool:
    """Exit 0 as in the pod, or the 143 of the lab after a complete doctor."""
    if "doctor-exit=0\n" in out:
        return True
    return "doctor-exit=143" in out and SETTLED in out and "Doctor complete." in out


@pytest.fixture(scope="module")
def runs() -> dict:
    tool = docker()
    jobs = [(a, n, False) for a, n in CASES] + [(a, CONTROL[a], True) for a in GATEWAYS]
    commands = [doctor_args(tool, *job) for job in jobs]
    # Each run is a container of its own: in parallel, so that the file stays short.
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        outputs = dict(zip(jobs, pool.map(run, commands), strict=True))
    for (agent, name, retired), out in outputs.items():
        kind = "retired-key" if retired else "as-git"
        warnings.warn(f"LAB doctor {agent} {name} {kind}\n" + "\n".join(lines(out)), stacklevel=1)
    return outputs


@pytest.mark.parametrize(("agent", "name"), CASES)
def test_the_doctor_reads_the_config_of_the_gateway_and_finishes(runs, agent, name):
    out = runs[(agent, name, False)]
    assert [r for r in REFUSALS if r in out] == [], cut(out)
    assert "Doctor complete." in out and "Doctor stopped" not in out, cut(out)
    assert finished(out), cut(out)


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_retired_key_makes_the_doctor_refuse_the_config(runs, agent):
    # The step as it was before: the same config with the retired key.
    out = runs[(agent, CONTROL[agent], True)]
    assert "Unrecognized key" in out and "heartbeat" in out, cut(out)
    assert "Config unavailable" in out, cut(out)
