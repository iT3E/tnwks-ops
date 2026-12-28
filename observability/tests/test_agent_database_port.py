"""The init step port of phase 4 of infra (tnwks-coe effort 0017, task 5.6,
owner ruling R17): the script shared/scripts/database-port.sh, the two config
files of the gateway, the DSN, the egress rule and the place of the step in
the pod.

The way back (port-back, shared/scripts/database-back.sh) is the exact
inverse: the same families, the same two marks on agent-state, and the same
database key in its config file openclaw-port-back.json. Its test pins the
same constants.

The script cases that port need node (the script edits the JSON copy with it),
as the image of the gateway has; a fake openclaw stands in for the product.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SCRIPT = AGENTS / "shared/scripts/database-port.sh"
AGENT = AGENTS / "infra/agent"
COMPONENT = ROOT / "kubernetes/components/agent-policy-check/kustomization.yaml"
PROGRESS = "/home/node/data/.tnwks-database-port"
PORTED = "/home/node/data/.tnwks-database-ported"
FAMILIES = ["state", "agent"]
DATABASE = {
    "postgres": {
        "connection": {"source": "env", "provider": "default", "id": "OPENCLAW_DATABASE_DSN"},
        "schemaPrefix": "openclaw",
        # The copies that update and Doctor take before a migration stay on the
        # cluster (restore_<uuid> schemas), whose backup is barman-cloud.
        "recoveryCaptures": "server",
    },
    "families": {"state": {"engine": "postgres"}, "agent": {"engine": "postgres"}},
}
SECRET = {"name": "openclaw-infra-pg-app", "key": "uri"}
# policy-check reads the port key on infra (R17 point 10 as amended).
PORT_KEY = "/home/node/config/openclaw-port.json"
# Each container of the infra pod that runs OpenClaw with the gateway key
# (R17 of the owner, point 2 and point 10). archive shares the env list of
# recover-lock. The Component injects policy-check; a patch of the infra app
# gives it the DSN.
WITH_DSN = {"policy-check", "archive", "recover-lock", "port", "official-plugins",
            "auth-keys", "memory-index", "agent", "backup"}
DOCTOR = "doctor --fix --non-interactive"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

FAKE = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(" ".join(a) + "\\n")
if a[0] == "doctor":
    sys.exit(1 if os.environ.get("FAKE_FAIL") == "doctor" else 0)
family, to = a[a.index("--family") + 1], a[a.index("--to") + 1]
key = ("back " if to == "sqlite" else "") + family + (" dry" if "--dry-run" in a else "")
if os.environ.get("FAKE_FAIL") == key:
    sys.exit(1)
if "--dry-run" not in a and to == "postgres":
    p = os.environ["OPENCLAW_CONFIG_PATH"]
    c = json.load(open(p))
    c["database"].setdefault("families", {})[family] = {"engine": "postgres"}
    c["database"].update(json.loads(os.environ.get("FAKE_EXTRA", "{}")))
    json.dump(c, open(p, "w"), indent=2)
"""


def pod():
    path = AGENT / "app/deployment.yaml"
    return yaml.safe_load(path.read_text())["spec"]["template"]["spec"]


def container(name, spec=None):
    spec = spec or pod()
    (found,) = [c for c in spec["initContainers"] + spec["containers"] if c["name"] == name]
    return found


def values(c):
    return {e["name"]: e.get("value") for e in c.get("env", [])}


def config(name):
    return json.loads((AGENT / "config" / name).read_text())


class Rig:
    def __init__(self, tmp: Path, progress=None, ported=False):
        state = tmp / "state"
        state.mkdir()
        self.progress = state / ".tnwks-database-port"
        self.ported = state / ".tnwks-database-ported"
        if progress is not None:
            self.progress.write_text("".join(f"{f}\n" for f in progress))
        if ported:
            self.ported.write_text("2026-12-16T06:00:00Z ported state agent back=ok\n")
        identity = tmp / "identity-scopes.json"
        identity.write_text("{}\n")
        fake = tmp / "openclaw"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        self.log = tmp / "openclaw.log"
        self.log.write_text("")
        self.copy = tmp / "work/openclaw.json"
        self.env = dict(os.environ, FAKE_LOG=str(self.log), OPENCLAW_CLI=str(fake),
                        NPM_CACHE=str(tmp / "no-npm-cache"))
        self.env.update({k: v for k, v in values(container("port")).items() if v})
        self.env.update(PROGRESS=str(self.progress), PORTED=str(self.ported),
                        IDENTITY=str(identity), OPENCLAW_CONFIG_PATH=str(self.copy),
                        CONFIG_SRC=str(AGENT / "config/openclaw-port.json"),
                        GATEWAY=str(AGENT / "config/openclaw.json"))

    def run(self, **extra):
        return subprocess.run(["sh", str(SCRIPT)], env={**self.env, **extra}, capture_output=True,
                              text=True, timeout=60, check=False)

    def calls(self):
        return self.log.read_text().splitlines()

    def mark(self):
        return self.progress.read_text() if self.progress.exists() else None


def port(family, to="postgres", dry=False):
    return f"database port --family {family} --to {to}{' --dry-run' if dry else ''}"


ALL = [DOCTOR, port("state", dry=True), port("state"), port("agent", dry=True), port("agent")]
BACK = [port("state", "sqlite", dry=True), port("agent", "sqlite", dry=True)]


def test_the_marker_makes_port_skip(tmp_path):
    rig = Rig(tmp_path, ported=True)
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "port: result=skipped reason=marker"
    assert rig.calls() == []
    assert not rig.copy.exists()
    assert rig.mark() is None


@needs_node
def test_port_ports_state_and_agent_keeps_the_mark_and_writes_the_marker(tmp_path):
    rig = Rig(tmp_path)
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert rig.calls() == ALL + BACK
    assert done.stdout.splitlines()[-1] == "port: result=ok families=state,agent back=ok"
    # The progress mark stays, in the form port-back reads: one family a line.
    assert rig.mark() == "state\nagent\n"
    assert rig.ported.read_text().split()[1:] == ["ported", "state", "agent", "back=ok"]
    assert json.loads(rig.copy.read_text())["database"] == DATABASE
    rig.log.write_text("")
    again = rig.run()
    assert again.returncode == 0, again.stderr
    assert again.stdout.strip() == "port: result=skipped reason=marker"
    assert rig.calls() == []


@needs_node
def test_a_start_after_a_stop_ports_only_the_families_not_in_the_mark(tmp_path):
    rig = Rig(tmp_path, ["state"])
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert "port: family=state result=skipped reason=progress" in done.stdout
    assert rig.calls() == [DOCTOR, port("agent", dry=True), port("agent")] + BACK
    assert rig.mark() == "state\nagent\n"
    assert rig.ported.exists()
    assert json.loads(rig.copy.read_text())["database"] == DATABASE


@needs_node
@pytest.mark.parametrize(
    ("fail", "reason", "calls", "mark"),
    [
        ("doctor", "doctor", ALL[:1], None),
        ("state dry", "dry-run-state", ALL[:2], None),
        ("state", "port-state", ALL[:3], None),
        ("agent dry", "dry-run-agent", ALL[:4], "state\n"),
        ("agent", "port-agent", ALL[:5], "state\n"),
    ],
)
def test_a_failure_stops_the_start_and_writes_no_marker(tmp_path, fail, reason, calls, mark):
    rig = Rig(tmp_path)
    done = rig.run(FAKE_FAIL=fail)
    assert done.returncode == 1
    assert f"port: result=failed reason={reason}" in done.stderr
    assert rig.calls() == calls
    assert rig.mark() == mark
    assert not rig.ported.exists()


@needs_node
def test_a_database_key_that_differs_from_the_gateway_stops_the_start(tmp_path):
    rig = Rig(tmp_path)
    done = rig.run(FAKE_EXTRA='{"engine": "postgres"}')
    assert done.returncode == 1
    assert "port: result=failed reason=config-differs" in done.stderr
    assert rig.calls() == ALL
    assert rig.mark() == "state\nagent\n"
    assert not rig.ported.exists()


@needs_node
def test_port_logs_the_family_it_ported(tmp_path):
    # put_list writes the mark with a variable of its own, so the loop keeps
    # its family for the log line.
    rig = Rig(tmp_path)
    done = rig.run()
    assert done.returncode == 0, done.stderr
    for family in FAMILIES:
        assert f"port: family={family} to=postgres result=ok" in done.stdout, done.stdout


@needs_node
def test_a_difference_logs_both_database_keys_masked(tmp_path):
    rig = Rig(tmp_path)
    # Built in parts, so that no scanner reads a credential in the source.
    url = "postgresql://" + "lab-user" + ":" + "lab-pass" + "@db.example.invalid/app"
    done = rig.run(FAKE_EXTRA=json.dumps({"note": url}))
    assert done.returncode == 1
    assert "port: result=failed reason=config-differs" in done.stderr
    lines = done.stderr.splitlines()
    (copy,) = [x for x in lines if x.startswith("port: compare copy=")]
    (gateway,) = [x for x in lines if x.startswith("port: compare gateway=")]
    assert "postgresql://***@db.example.invalid/app" in copy, copy
    assert "lab-pass" not in done.stderr, done.stderr
    assert json.loads(gateway.split("=", 1)[1]) == config("openclaw.json")["database"]
    assert json.loads(copy.split("=", 1)[1])["families"] == DATABASE["families"]


@needs_node
def test_the_compare_normalises_the_order_of_the_keys(tmp_path):
    gateway = config("openclaw.json")
    d = gateway["database"]
    gateway["database"] = {"families": dict(reversed(list(d["families"].items()))),
                           "postgres": dict(reversed(list(d["postgres"].items())))}
    other = tmp_path / "gateway.json"
    other.write_text(json.dumps(gateway))
    rig = Rig(tmp_path)
    done = rig.run(GATEWAY=str(other))
    assert done.returncode == 0, done.stderr
    assert "port: compare=ok" in done.stdout


@needs_node
def test_a_failed_dry_run_back_is_logged_and_the_marker_still_goes(tmp_path):
    # Awaits the confirmation of the owner: the data is on the database
    # already, so a failed dry run of the way back does not stop the start.
    rig = Rig(tmp_path)
    done = rig.run(FAKE_FAIL="back agent dry")
    assert done.returncode == 0, done.stderr
    assert "port: family=agent back-dry-run=failed" in done.stdout
    assert done.stdout.splitlines()[-1] == "port: result=warn families=state,agent back=failed"
    assert rig.ported.read_text().split()[-1] == "back=failed"
    assert rig.mark() == "state\nagent\n"


def test_an_unknown_family_in_the_progress_mark_fails(tmp_path):
    rig = Rig(tmp_path, ["state", "plugins"])
    done = rig.run()
    assert done.returncode == 1
    assert "port: result=failed reason=bad-progress" in done.stderr
    assert rig.calls() == []
    assert not rig.ported.exists()


def test_port_runs_after_recover_lock_and_right_before_the_plugins():
    names = [c["name"] for c in pod()["initContainers"]]
    assert names.index("recover-lock") < names.index("port") == names.index("official-plugins") - 1
    step = container("port")
    assert step["command"] == ["sh", "/scripts/database-port.sh"]
    env = values(step)
    assert env["CONFIG_SRC"] == "/home/node/config/openclaw-port.json"
    assert env["GATEWAY"] == "/home/node/config/openclaw.json"
    assert env["IDENTITY"] == "/home/node/config/identity-scopes.json"
    assert env["FAMILIES"].split() == FAMILIES
    assert env["PROGRESS"] == PROGRESS
    assert env["PORTED"] == PORTED
    assert env["OPENCLAW_CONFIG_PATH"] == "/tmp/port/openclaw.json"
    assert "OPENCLAW_CONFIG_READONLY" not in env
    mounts = {m["mountPath"]: m.get("readOnly", False) for m in step["volumeMounts"]}
    assert mounts["/home/node/data"] is False and mounts["/tmp"] is False


def test_the_gateway_key_has_state_and_agent_on_postgres_and_the_port_key_no_override():
    gateway, port_key = config("openclaw.json"), config("openclaw-port.json")
    assert gateway["database"] == DATABASE
    assert list(gateway["database"]["families"]) == FAMILIES
    assert port_key["database"] == {"postgres": DATABASE["postgres"]}
    rest = {k: v for k, v in gateway.items() if k != "database"}
    assert rest == {k: v for k, v in port_key.items() if k != "database"}


def dsn(spec):
    return {c["name"]: e["valueFrom"]["secretKeyRef"]
            for c in spec.get("initContainers", []) + spec["containers"]
            for e in c.get("env", []) if e["name"] == "OPENCLAW_DATABASE_DSN"}


def test_the_dsn_is_a_required_key_in_each_openclaw_container_of_the_infra_pod():
    # Required: after phase 4 the gateway can not run without it, so a missing
    # Secret stops the pod at once (only port-back of the way back has it
    # optional).
    assert dsn(pod()) == {name: SECRET for name in WITH_DSN - {"policy-check"}}
    app = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    ops = [op for p in app["patches"] for op in yaml.safe_load(p["patch"])]
    assert ops == [
        {"op": "test", "path": "/spec/template/spec/initContainers/1/name",
         "value": "policy-check"},
        {"op": "add", "path": "/spec/template/spec/initContainers/1/env/-",
         "value": {"name": "OPENCLAW_DATABASE_DSN", "valueFrom": {"secretKeyRef": SECRET}}},
        {"op": "test", "path": "/spec/template/spec/initContainers/1/env/0/name",
         "value": "OPENCLAW_CONFIG_PATH"},
        {"op": "replace", "path": "/spec/template/spec/initContainers/1/env/0/value",
         "value": PORT_KEY},
        {"op": "test", "path": "/spec/template/spec/initContainers/1/volumeMounts/2/name",
         "value": "policy-check-tmp"},
        {"op": "add", "path": "/spec/template/spec/initContainers/1/volumeMounts/2/subPath",
         "value": "tmp"},
    ]
    # values-check, the first container, makes that private directory.
    values = pod()["initContainers"][0]
    assert values["name"] == "values-check"
    assert {"name": "policy-check-tmp", "mountPath": "/scratch"} in values["volumeMounts"]
    assert values["command"][2].splitlines()[:3] == [
        "set -eu", "mkdir -p /scratch/tmp", "chmod 0700 /scratch/tmp"]
    component = COMPONENT.read_text()
    assert "path: /spec/template/spec/initContainers/1\n" in component
    assert "OPENCLAW_DATABASE_DSN" not in component


@pytest.mark.skipif(shutil.which("kustomize") is None, reason="kustomize not installed")
def test_the_rendered_infra_pod_has_the_dsn_in_exactly_the_nine_openclaw_containers():
    out = subprocess.run(
        ["kustomize", "build", "--load-restrictor", "LoadRestrictionsNone", str(AGENT / "app")],
        capture_output=True, text=True, check=True, timeout=180).stdout
    (deployment,) = [d for d in yaml.safe_load_all(out)
                     if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    spec = deployment["spec"]["template"]["spec"]
    assert dsn(spec) == {name: SECRET for name in WITH_DSN}
    names = [c["name"] for c in spec["initContainers"]]
    assert names[1] == "policy-check"
    assert names.index("recover-lock") < names.index("port") == names.index("official-plugins") - 1


@pytest.mark.skipif(shutil.which("kustomize") is None, reason="kustomize not installed")
def test_the_rendered_policy_check_of_infra_reads_the_port_key():
    # R17 point 10 as amended: policy-check reads openclaw-port.json, from the
    # config volume, which projects the whole ConfigMap agent-config.
    out = subprocess.run(
        ["kustomize", "build", "--load-restrictor", "LoadRestrictionsNone", str(AGENT / "app")],
        capture_output=True, text=True, check=True, timeout=180).stdout
    (deployment,) = [d for d in yaml.safe_load_all(out)
                     if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    spec = deployment["spec"]["template"]["spec"]
    (check,) = [c for c in spec["initContainers"] if c["name"] == "policy-check"]
    paths = [e["value"] for e in check["env"] if e["name"] == "OPENCLAW_CONFIG_PATH"]
    assert paths == [PORT_KEY]
    mounts = {m["mountPath"]: m["name"] for m in check["volumeMounts"]}
    assert mounts["/home/node/config"] == "config"
    (volume,) = [v for v in spec["volumes"] if v["name"] == "config"]
    maps = [s["configMap"] for s in volume["projected"]["sources"] if "configMap" in s]
    assert [m["name"].startswith("agent-config") for m in maps] == [True]
    assert "items" not in maps[0]


def test_only_infra_points_policy_check_at_the_port_key():
    # The Component keeps the gateway key for every gateway; only the patch of
    # the infra app changes the config path of policy-check.
    component = COMPONENT.read_text()
    assert "value: /home/node/config/openclaw.json" in component
    assert "openclaw-port.json" not in component
    # household (phase 6) has its own port step and its own patch
    # (test_household_database_port.py).
    others = [p for p in AGENTS.glob("*/agent/app/*.yaml")
              if p.parts[-4] not in ("infra", "household")]
    assert others
    for path in others:
        text = path.read_text()
        assert "openclaw-port.json" not in text, path
        assert "initContainers/1/env" not in text, path


def test_no_other_gateway_gets_the_dsn():
    # household (phase 6) has its own port step and its own patch
    # (test_household_database_port.py).
    others = [p for p in AGENTS.glob("*/agent/app/*.yaml")
              if p.parts[-4] not in ("infra", "household")]
    assert others
    for path in others:
        text = path.read_text()
        assert "OPENCLAW_DATABASE_DSN" not in text, path
        assert "openclaw-infra-pg" not in text, path


def test_the_script_and_the_port_key_are_in_the_config_maps_of_the_pod():
    app = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    files = {g["name"]: g.get("files", []) for g in app["configMapGenerator"]}
    assert "openclaw-port.json=../config/openclaw-port.json" in files["agent-config"]
    assert "database-port.sh=../../../shared/scripts/database-port.sh" in files["agent-scripts"]


def test_archive_reads_no_config_before_port():
    # archive runs before port and has no config volume: its one OpenClaw call
    # is the version (scripts/archive-state.sh), which selects no engine.
    step = container("archive")
    assert "/home/node/config" not in {m["mountPath"] for m in step["volumeMounts"]}
    script = (AGENTS / "shared/scripts/archive-state.sh").read_text()
    calls = [line for line in script.splitlines() if "openclaw.mjs" in line]
    assert calls
    assert all("openclaw.mjs --version" in line for line in calls)


def test_official_plugins_runs_after_port_with_the_dsn():
    # The product opens the PostgreSQL connection in install-official-plugins
    # once state is on postgres (CI log at c83fce88), so the step needs the
    # data that port moved and the DSN.
    spec = pod()
    names = [c["name"] for c in spec["initContainers"]]
    assert names.index("port") < names.index("official-plugins")
    assert dsn(spec)["official-plugins"] == SECRET


def test_the_netpol_has_one_egress_rule_to_the_database_cluster_on_5432():
    docs = [d for d in yaml.safe_load_all((AGENT / "app/networkpolicy.yaml").read_text()) if d]
    specs = [s for d in docs for s in [d.get("spec") or {}, *(d.get("specs") or [])]]
    rules = [r for s in specs for r in s.get("egress", [])
             if any("cnpg.io/cluster" in e.get("matchLabels", {})
                    for e in r.get("toEndpoints", []))]
    assert rules == [{
        "toEndpoints": [{"matchLabels": {
            "io.kubernetes.pod.namespace": "agents-infra",
            "cnpg.io/cluster": "openclaw-infra-pg",
            "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}",
        }}],
        "toPorts": [{"ports": [{"port": "5432", "protocol": "TCP"}]}],
    }]


def test_recover_lock_reads_the_port_key_until_the_marker():
    # The product refuses the gateway key on the SQLite stores of before the
    # port ("PostgreSQL Gateway recovery requires its original anchor", the lab
    # in test_infra_native_browser_port.py), so infra's step reads the port key
    # until port wrote the marker. The other gateways run the script as it is
    # (test_agent_state_lock.py).
    step = container("recover-lock")
    assert step["command"][:2] == ["sh", "-c"] and len(step["command"]) == 3
    script = step["command"][2]
    assert f"if [ -e {PORTED} ]; then" in script
    assert 'echo "recover-lock config=gateway"' in script
    assert 'echo "recover-lock config=port"' in script
    assert "export OPENCLAW_CONFIG_PATH=/home/node/config/openclaw-port.json" in script
    assert script.rstrip().endswith("exec sh /scripts/recover-lock.sh")
    env = {e["name"]: e.get("value") for e in step["env"]}
    assert env["OPENCLAW_CONFIG_PATH"] == "/home/node/config/openclaw.json"
    assert "/home/node/config" in {m["mountPath"] for m in step["volumeMounts"]}
