"""The daily backup of each agent whose config includes a file.

The kubelet makes each file of a projected volume a link
(`identity-scopes.json -> ..data/...`), and the backup command of the product
refuses an include file that is a link ("include alias cannot be represented
in this archive", wrapped as "file identity could not be pinned"). main hit
it first (#2415, container test in test_main_agent_backup.py). infra hit it
after its config began to include ./identity-scopes.json (#2941): the backup
container failed at each start and the pod stayed not ready. So each agent
that includes a file runs its backup on a copy of the config, and the copy
names the root file and each include, so a new include breaks this test
before it breaks the backup.
"""

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"


def includes(node) -> set[str]:
    """Each file that the config includes, by its name."""
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$include":
                found |= {Path(v).name for v in ([value] if isinstance(value, str) else value)}
            else:
                found |= includes(value)
    elif isinstance(node, list):
        for value in node:
            found |= includes(value)
    return found


def agents_with_includes() -> list[str]:
    names = []
    for config in sorted(AGENTS.glob("*/agent/config/openclaw.json")):
        if includes(json.loads(config.read_text())):
            names.append(config.parents[2].name)
    return names


def backup(agent: str) -> dict:
    for d in yaml.safe_load_all((AGENTS / agent / "agent/app/deployment.yaml").read_text()):
        if d and d["kind"] == "Deployment":
            spec = d["spec"]["template"]["spec"]
            (only,) = [c for c in spec["containers"] if c["name"] == "backup"]
            return only
    raise AssertionError(f"no Deployment for {agent}")


def test_infra_and_main_include_a_file():
    # If this changes, the parametrized test below covers the new set.
    assert {"infra", "main"} <= set(agents_with_includes())


@pytest.mark.parametrize("agent", agents_with_includes())
def test_the_backup_runs_on_a_copy_of_each_file_of_the_config(agent):
    container = backup(agent)
    assert container["command"][:2] == ["sh", "-c"], agent
    script = container["command"][2]
    (copy,) = [line for line in script.splitlines() if line.strip().startswith("cp ")]
    copied = {Path(word).name for word in copy.split()[1:-1]}
    config = json.loads((AGENTS / agent / "agent/config/openclaw.json").read_text())
    assert copied == {"openclaw.json"} | includes(config), agent
    assert 'OPENCLAW_CONFIG_PATH="$d/openclaw.json" exec sh /scripts/daily-backup.sh' in script
    assert "${" not in script
    mounts = {m["name"]: m for m in container["volumeMounts"]}
    assert mounts["config"]["readOnly"] is True and mounts["tmp"]["mountPath"] == "/tmp"
