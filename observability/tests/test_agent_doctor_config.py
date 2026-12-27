"""No start of a gateway runs the doctor, and no config has its retired key.

The gateway migrates its state itself at the start (OpenClaw, docs/install/docker.md,
"Upgrading container images"). The doctor takes a full copy of the databases
first, which took 20 minutes of each start of infra (2026-12-26). So it is a
manual repair (docs/apps/agent-platform-runbook.md). The port runs it once,
in scripts/database-port.sh, before the first move of a store.

OpenClaw 2026.12.12 retired the config key agents.defaults.heartbeat, and a
config with the key makes the doctor and the gateway refuse it.
"""

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
FIXTURE = ROOT / "observability/tests/automations-lab/app/deployment.yaml"
GATEWAYS = ["infra", "household"]


def pod(path: Path) -> dict:
    (doc,) = [d for d in yaml.safe_load_all(path.read_text()) if d and d.get("kind") == "Deployment"]
    return doc["spec"]["template"]["spec"]


def command(container: dict) -> str:
    return json.dumps([*container.get("command", []), *container.get("args", [])])


@pytest.mark.parametrize("agent", GATEWAYS)
def test_no_start_of_a_gateway_runs_the_doctor(agent):
    spec = pod(AGENTS / agent / "agent/app/deployment.yaml")
    for c in spec["initContainers"] + spec["containers"]:
        assert c["name"] != "doctor"
        assert "openclaw.mjs doctor" not in command(c), c["name"]


@pytest.mark.parametrize("agent", GATEWAYS)
def test_the_first_start_of_a_release_has_time_to_migrate(agent):
    spec = pod(AGENTS / agent / "agent/app/deployment.yaml")
    (gateway,) = [c for c in spec["containers"] if c["name"] == "agent"]
    probe = gateway["startupProbe"]
    assert probe["periodSeconds"] * probe["failureThreshold"] >= 1800


def test_no_pod_and_no_config_carries_the_retired_key():
    for path in sorted(AGENTS.glob("*/agent/app/deployment.yaml")):
        spec = pod(path)
        for c in spec.get("initContainers", []) + spec["containers"]:
            assert "defaults.heartbeat" not in command(c), (path, c["name"])
    assert "defaults.heartbeat" not in FIXTURE.read_text()
    for path in sorted(AGENTS.glob("*/agent/config/*.json")):
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            assert "heartbeat" not in data.get("agents", {}).get("defaults", {}), path
