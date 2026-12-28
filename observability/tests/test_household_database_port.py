"""Phase 6 of household (tnwks-coe effort 0017, WS7, owner ruling R17): the
port of the stores of coordinator, finance and health to the database cluster
openclaw-household-pg, the same init step port as phase 4 of infra
(test_agent_database_port.py pins the shared script and its cases).

What differs from infra: policy-check gets no DSN (R17 point 10 names infra
only), so a patch of the household app points it at the port key, whose
families stay on SQLite; automations-sync, which infra does not have, reads
the port key with no DSN for the same reason. The backup checks the anchors
with the marks of port, but keeps the workspaces (phase 7 sets
BACKUP_NO_WORKSPACE).
"""

import json
import re
import subprocess
from pathlib import Path

import yaml
from test_agent_database_port import DATABASE, FAMILIES, PORTED, PROGRESS
from test_agent_rollout import kustomize

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
AGENT = AGENTS / "household/agent"
DB = AGENTS / "household/db/app/networkpolicy.yaml"
COMPONENT = ROOT / "kubernetes/components/agent-policy-check/kustomization.yaml"
CN = "$" "{CLUSTER_NAME}"
SECRET = {"name": "openclaw-household-pg-app", "key": "uri"}
PORT_KEY = "/home/node/config/openclaw-port.json"
GATEWAY_KEY = "/home/node/config/openclaw.json"
# Each container of the household pod that runs OpenClaw with the gateway key.
# archive, recover-lock and official-plugins share one env list. Not
# policy-check and not automations-sync: they read the port key, no DSN.
WITH_DSN = {"archive", "recover-lock", "port", "official-plugins",
            "auth-keys", "memory-index", "agent", "backup"}
PORT_KEY_NO_DSN = {"policy-check", "automations-sync"}


def deployment():
    for doc in yaml.safe_load_all((AGENT / "app/deployment.yaml").read_text()):
        if doc and doc.get("kind") == "Deployment":
            return doc
    raise AssertionError("no Deployment")


def pod():
    return deployment()["spec"]["template"]["spec"]


def rendered():
    out = subprocess.run([*kustomize(), "--load-restrictor", "LoadRestrictionsNone",
                          str(AGENT / "app")],
                         capture_output=True, text=True, check=True, timeout=180).stdout
    (found,) = [d for d in yaml.safe_load_all(out)
                if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    return found["spec"]["template"]["spec"]


def container(name, spec=None):
    spec = spec or pod()
    (found,) = [c for c in spec["initContainers"] + spec["containers"] if c["name"] == name]
    return found


def values(c):
    return {e["name"]: e.get("value") for e in c.get("env", [])}


def config(name):
    return json.loads((AGENT / "config" / name).read_text())


def dsn(spec):
    return {c["name"]: e["valueFrom"]["secretKeyRef"]
            for c in spec.get("initContainers", []) + spec["containers"]
            for e in c.get("env", []) if e["name"] == "OPENCLAW_DATABASE_DSN"}


def test_port_runs_after_recover_lock_and_right_before_the_plugins():
    names = [c["name"] for c in pod()["initContainers"]]
    assert names.index("archive") < names.index("recover-lock") < names.index("port")
    assert names.index("port") == names.index("official-plugins") - 1
    step = container("port")
    assert step["command"] == ["sh", "/scripts/database-port.sh"]
    env = values(step)
    assert env["CONFIG_SRC"] == PORT_KEY
    assert env["GATEWAY"] == GATEWAY_KEY
    assert env["IDENTITY"] == "/home/node/config/identity-scopes.json"
    assert env["FAMILIES"].split() == FAMILIES
    assert env["PROGRESS"] == PROGRESS
    assert env["PORTED"] == PORTED
    assert env["OPENCLAW_CONFIG_PATH"] == "/tmp/port/openclaw.json"
    assert env["OPENCLAW_STATE_DIR"] == "/home/node/data/state"
    assert "OPENCLAW_CONFIG_READONLY" not in env
    mounts = {m["mountPath"]: m.get("readOnly", False) for m in step["volumeMounts"]}
    assert mounts["/home/node/data"] is False and mounts["/tmp"] is False
    assert mounts["/home/node/config"] is True


def test_the_gateway_key_has_state_and_agent_on_postgres_and_the_port_key_no_override():
    gateway, port_key = config("openclaw.json"), config("openclaw-port.json")
    assert gateway["database"] == DATABASE
    assert list(gateway["database"]["families"]) == FAMILIES
    assert port_key["database"] == {"postgres": DATABASE["postgres"]}
    rest = {k: v for k, v in gateway.items() if k != "database"}
    assert rest == {k: v for k, v in port_key.items() if k != "database"}


def test_the_port_covers_each_agent_of_the_config():
    assert sorted(config("openclaw.json")["agents"]["entries"]) == [
        "coordinator", "finance", "health"]


def test_the_dsn_is_a_required_key_in_each_openclaw_container_of_the_household_pod():
    spec = pod()
    assert dsn(spec) == {name: SECRET for name in WITH_DSN}
    for c in spec["initContainers"] + spec["containers"]:
        for e in c.get("env", []):
            if e["name"] == "OPENCLAW_DATABASE_DSN":
                assert "optional" not in e["valueFrom"]["secretKeyRef"], c["name"]


def test_the_patch_points_policy_check_at_the_port_key_and_gives_it_no_dsn():
    app = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    ops = [op for p in app["patches"] for op in yaml.safe_load(p["patch"])]
    assert ops == [
        {"op": "test", "path": "/spec/template/spec/initContainers/1/name",
         "value": "policy-check"},
        {"op": "test", "path": "/spec/template/spec/initContainers/1/env/0/name",
         "value": "OPENCLAW_CONFIG_PATH"},
        {"op": "replace", "path": "/spec/template/spec/initContainers/1/env/0/value",
         "value": PORT_KEY},
        {"op": "test", "path": "/spec/template/spec/initContainers/1/volumeMounts/2/name",
         "value": "policy-check-tmp"},
        {"op": "add", "path": "/spec/template/spec/initContainers/1/volumeMounts/2/subPath",
         "value": "tmp"},
    ]
    assert "OPENCLAW_DATABASE_DSN" not in COMPONENT.read_text()


def test_the_rendered_pod_has_the_dsn_in_exactly_the_eight_openclaw_containers():
    spec = rendered()
    assert dsn(spec) == {name: SECRET for name in WITH_DSN}
    names = [c["name"] for c in spec["initContainers"]]
    assert names[1] == "policy-check"
    assert names.index("recover-lock") < names.index("port") == names.index("official-plugins") - 1


def test_the_rendered_policy_check_and_automations_sync_read_the_port_key():
    spec = rendered()
    for name in sorted(PORT_KEY_NO_DSN):
        c = container(name, spec)
        paths = [e["value"] for e in c["env"] if e["name"] == "OPENCLAW_CONFIG_PATH"]
        assert paths == [PORT_KEY], name
        assert "OPENCLAW_DATABASE_DSN" not in {e["name"] for e in c["env"]}, name
        mounts = {m["mountPath"]: m["name"] for m in c["volumeMounts"]}
        assert mounts["/home/node/config"] == "config", name
    (volume,) = [v for v in spec["volumes"] if v["name"] == "config"]
    maps = [s["configMap"] for s in volume["projected"]["sources"] if "configMap" in s]
    assert [m["name"].startswith("agent-config") for m in maps] == [True]
    assert "items" not in maps[0]


def test_the_script_and_the_port_key_are_in_the_config_maps_of_the_pod():
    app = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    files = {g["name"]: g.get("files", []) for g in app["configMapGenerator"]}
    assert "openclaw-port.json=../config/openclaw-port.json" in files["agent-config"]
    assert "database-port.sh=../../../shared/scripts/database-port.sh" in files["agent-scripts"]


def test_the_netpol_has_one_egress_rule_to_the_database_cluster_on_5432():
    docs = [d for d in yaml.safe_load_all((AGENT / "app/networkpolicy.yaml").read_text()) if d]
    specs = [s for d in docs for s in [d.get("spec") or {}, *(d.get("specs") or [])]]
    rules = [r for s in specs for r in s.get("egress", [])
             if any("cnpg.io/cluster" in e.get("matchLabels", {})
                    for e in r.get("toEndpoints", []))]
    assert rules == [{
        "toEndpoints": [{"matchLabels": {
            "io.kubernetes.pod.namespace": "agents-household",
            "cnpg.io/cluster": "openclaw-household-pg",
            "io.cilium.k8s.policy.cluster": CN,
        }}],
        "toPorts": [{"ports": [{"port": "5432", "protocol": "TCP"}]}],
    }]


def test_the_database_cluster_lets_the_gateway_pod_in_on_5432():
    (policy,) = [d for d in yaml.safe_load_all(DB.read_text()) if d]
    assert policy["spec"]["endpointSelector"]["matchLabels"] == {
        "cnpg.io/cluster": "openclaw-household-pg"}
    rules = [r for r in policy["spec"]["ingress"]
             if any(e.get("matchLabels", {}).get("app.kubernetes.io/name") == "agent"
                    for e in r.get("fromEndpoints", []))]
    assert rules == [{
        "fromEndpoints": [{"matchLabels": {
            "app.kubernetes.io/name": "agent",
            "io.cilium.k8s.policy.cluster": CN,
        }}],
        "toPorts": [{"ports": [{"port": "5432", "protocol": "TCP"}]}],
    }]
    labels = deployment()["spec"]["template"]["metadata"]["labels"]
    assert labels["app.kubernetes.io/name"] == "agent"


def test_recover_lock_reads_the_port_key_until_the_marker():
    step = container("recover-lock")
    assert step["command"][:2] == ["sh", "-c"] and len(step["command"]) == 3
    script = step["command"][2]
    assert f"if [ -e {PORTED} ]; then" in script
    assert 'echo "recover-lock config=gateway"' in script
    assert 'echo "recover-lock config=port"' in script
    assert f"export OPENCLAW_CONFIG_PATH={PORT_KEY}" in script
    assert script.rstrip().endswith("exec sh /scripts/recover-lock.sh")
    assert values(step)["OPENCLAW_CONFIG_PATH"] == GATEWAY_KEY


def test_the_backup_checks_the_anchors_of_the_three_agents_and_leaves_out_the_workspaces():
    script = container("backup")["command"][2]
    last = script.strip().splitlines()[-1]
    assert f"PORTED={PORTED} PROGRESS={PROGRESS} " in last
    agents = re.search(r"BACKUP_AGENTS=('[^']*'|\S+)", last)[1].strip("'").split()
    assert agents == sorted(config("openclaw.json")["agents"]["entries"])
    # The workspaces are shares, with a SnapshotPolicy each (effort 0017).
    assert " BACKUP_NO_WORKSPACE=1 " in " " + last
    skip = "ARCHIVE_SKIP=" + " ".join(f"workspace-{a}" for a in agents)
    assert container("archive")["command"] == ["env", skip, "sh", "/scripts/archive-state.sh"]
    assert "INSTRUCTION_WORKSPACES=" in last
    # The scratch of the export on the state volume, emptied at each start.
    assert "s=/home/node/data/archives/scratch" in script
    assert 'chmod 0700 "$s"' in script
    assert 'export TMPDIR="$s"' in script
