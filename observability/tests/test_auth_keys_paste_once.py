"""The model key of infra and the household is pasted only when it changed.

In OpenClaw a paste of an API key (models auth paste-api-key) is a new
sign-in even with the same bytes: it gives the auth profile a new
authorization lifetime, and each automation recorded on the old one stops
with "signed in again or replaced" (the dreaming jobs, the heartbeat jobs and
the finance jobs after each pod start, 2026-12-04 and 2026-12-05). So the
auth-keys step keeps the sha256 of the last pasted key in the state and
pastes only when it differs.

With the same key the step runs no command on the database: on PostgreSQL only
the gateway migrates it, and before that each command of the CLI fails with
"Agent database migration requires stopped-writer maintenance". The step then
stopped the start of each update with a new agent schema (iT3E/tnwks-agent-image
pull request 101, 2026-12-27).
"""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
DEPLOYMENTS = {"infra": ["infra"], "household": ["coordinator", "finance", "health"]}


def auth_keys(domain: str) -> str:
    docs = yaml.safe_load_all((AGENTS / domain / "agent/app/deployment.yaml").read_text())
    (d,) = [d for d in docs if d and d["kind"] == "Deployment"]
    (c,) = [c for c in d["spec"]["template"]["spec"]["initContainers"] if c["name"] == "auth-keys"]
    assert c["command"][:2] == ["sh", "-c"]
    return c["command"][2]


# Stands in for node: it logs each command of the CLI, and hashes the key.
NODE = """#!/bin/sh
if [ "$1" = /app/openclaw.mjs ]; then
  shift
  echo "$*" >> "$LOG"
  case "$*" in
    *paste-api-key*) cat > /dev/null; exit 1 ;;
    *"order set"*) exit "$ORDER" ;;
  esac
  exit 0
fi
case "$2" in *createHash*) sha256sum | cut -d" " -f1 ;; *) cat > /dev/null ;; esac
"""


def run(domain: str, tmp_path: Path, key: str, order: int = 0) -> tuple[int, list[str], list[str]]:
    """The exit code, the lines, and the commands on the auth profiles."""
    tools, log = tmp_path / "bin", tmp_path / "log"
    tools.mkdir(exist_ok=True)
    for name, text in (("node", NODE), ("sleep", "#!/bin/sh\n")):
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    log.write_text("")
    env = {"PATH": f"{tools}:{os.environ['PATH']}", "LOG": str(log), "ORDER": str(order),
           "OPENCLAW_STATE_DIR": str(tmp_path / "state")}
    env |= {f"LITELLM_KEY_{i.upper()}": f"{key}-{i}" for i in DEPLOYMENTS[domain]}
    done = subprocess.run(["sh", "-c", auth_keys(domain)], env=env, capture_output=True, text=True, check=False)
    models = [line for line in log.read_text().splitlines() if line.startswith("models")]
    return done.returncode, done.stdout.splitlines(), models


@pytest.mark.parametrize("domain", sorted(DEPLOYMENTS))
def test_the_same_key_runs_no_command_on_the_database(domain, tmp_path):
    ids = DEPLOYMENTS[domain]
    code, lines, models = run(domain, tmp_path, "one")
    assert (code, lines) == (0, [f"auth-keys agent={i} pasted=yes" for i in ids] + ["auth-keys result=done"])
    assert len(models) == 2 * len(ids)
    # The order step would fail, as on a database that is not migrated yet.
    code, lines, models = run(domain, tmp_path, "one", order=1)
    assert (code, lines) == (0, [f"auth-keys agent={i} pasted=no" for i in ids] + ["auth-keys result=done"])
    assert models == []


@pytest.mark.parametrize("domain", sorted(DEPLOYMENTS))
def test_a_new_key_is_pasted_and_a_failure_stops_the_start(domain, tmp_path):
    first = DEPLOYMENTS[domain][0]
    assert run(domain, tmp_path, "one")[0] == 0
    code, lines, _ = run(domain, tmp_path, "two", order=1)
    assert (code, lines) == (1, [f"auth-keys result=failed step=order agent={first}"])
    # The digest of a key that was not proven is not kept, so the old key is
    # pasted again too.
    assert not (tmp_path / "state/auth-keys" / f"litellm-{first}").exists()
    assert f"auth-keys agent={first} pasted=yes" in run(domain, tmp_path, "one")[1]


def test_both_gateways_run_the_same_script():
    infra, household = auth_keys("infra"), auth_keys("household")
    assert "for id in infra; do" in infra
    assert infra.replace("for id in infra; do", "for id in coordinator finance health; do") == household
