"""The init step port-back of the way back of infra from its database cluster
(tnwks-coe effort 0017, phase 4, owner ruling R17): the script
shared/scripts/database-back.sh, its config file and its place in the pod.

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
SCRIPT = AGENTS / "shared/scripts/database-back.sh"
AGENT = AGENTS / "infra/agent"
PROGRESS = "/home/node/data/.tnwks-database-port"
PORTED = "/home/node/data/.tnwks-database-ported"
DATABASE = {
    "postgres": {
        "connection": {"source": "env", "provider": "default", "id": "OPENCLAW_DATABASE_DSN"},
        "schemaPrefix": "openclaw",
    },
    "families": {"state": {"engine": "postgres"}, "agent": {"engine": "postgres"}},
}
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

FAKE = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
p = os.environ["OPENCLAW_CONFIG_PATH"]
c = json.load(open(p))
fams = c.get("database", {}).get("families", {})
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(" ".join(a) + " | " + ",".join(sorted(fams)) + "\\n")
if a[:2] != ["database", "port"]:
    sys.exit(3)
family, to = a[a.index("--family") + 1], a[a.index("--to") + 1]
if os.environ.get("FAKE_FAIL") == family + (" dry" if "--dry-run" in a else ""):
    sys.exit(1)
if "--dry-run" not in a:
    families = c.setdefault("database", {}).setdefault("families", {})
    if to == "sqlite":
        families.pop(family, None)
    else:
        families[family] = {"engine": "postgres"}
    json.dump(c, open(p, "w"))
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


class Rig:
    def __init__(self, tmp: Path, progress=None, ported=False):
        state = tmp / "state"
        state.mkdir()
        self.progress = state / ".tnwks-database-port"
        self.ported = state / ".tnwks-database-ported"
        if progress is not None:
            self.progress.write_text("".join(f"{f}\n" for f in progress))
        if ported:
            self.ported.write_text("2026-12-16T06:00:00Z ported\n")
        identity = tmp / "identity-scopes.json"
        identity.write_text("{}\n")
        fake = tmp / "openclaw"
        fake.write_text(FAKE)
        fake.chmod(0o755)
        self.log = tmp / "openclaw.log"
        self.log.write_text("")
        self.copy = tmp / "work/openclaw.json"
        self.env = dict(os.environ, FAKE_LOG=str(self.log), OPENCLAW_CLI=str(fake))
        self.env.update({k: v for k, v in values(container("port-back")).items() if v})
        self.env.update(PROGRESS=str(self.progress), PORTED=str(self.ported),
                        IDENTITY=str(identity), OPENCLAW_CONFIG_PATH=str(self.copy),
                        CONFIG_SRC=str(AGENT / "config/openclaw-port-back.json"),
                        OPENCLAW_DATABASE_DSN="set-by-the-test")

    def run(self, *args, **extra):
        return subprocess.run(["sh", str(SCRIPT), *args], env={**self.env, **extra},
                              capture_output=True, text=True, timeout=60, check=False)

    def calls(self):
        return self.log.read_text().splitlines()


def port(family, seen, dry=False):
    return f"database port --family {family} --to sqlite{' --dry-run' if dry else ''} | {seen}"


def test_with_no_mark_port_back_runs_nothing(tmp_path):
    rig = Rig(tmp_path)
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "port-back: result=skipped reason=not-ported"
    assert rig.calls() == []
    assert not rig.copy.exists()


def marks(rig):
    text = rig.progress.read_text() if rig.progress.exists() else None
    return text, rig.ported.exists()


def test_with_no_mark_and_no_dsn_port_back_still_skips(tmp_path):
    # The key of the DSN is optional: infra starts when the Secret is gone.
    rig = Rig(tmp_path)
    del rig.env["OPENCLAW_DATABASE_DSN"]
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "port-back: result=skipped reason=not-ported"
    assert rig.calls() == []
    assert not rig.copy.exists()


@pytest.mark.parametrize(
    ("progress", "ported"),
    [(["state", "agent"], True), (["state"], False), ([], True), (None, True)],
)
def test_a_mark_with_no_dsn_fails_and_keeps_the_marks(tmp_path, progress, ported):
    rig = Rig(tmp_path, progress, ported)
    del rig.env["OPENCLAW_DATABASE_DSN"]
    before = marks(rig)
    done = rig.run()
    assert done.returncode == 1
    assert "port-back: result=failed reason=no-dsn" in done.stderr
    assert rig.calls() == []
    assert not rig.copy.exists()
    assert marks(rig) == before


@needs_node
def test_port_back_ports_each_listed_family_then_removes_both_marks(tmp_path):
    rig = Rig(tmp_path, ["state", "agent"], ported=True)
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert rig.calls() == [port("state", "agent,state", dry=True), port("state", "agent,state"),
                           port("agent", "agent", dry=True), port("agent", "agent")]
    assert not rig.progress.exists()
    assert not rig.ported.exists()
    database = json.loads(rig.copy.read_text())["database"]
    assert database.get("families", {}) == {}
    assert database["postgres"] == DATABASE["postgres"]
    assert done.stdout.splitlines()[-1] == "port-back: result=ok families=state,agent"


@needs_node
def test_a_port_that_stopped_after_state_ports_back_only_state(tmp_path):
    rig = Rig(tmp_path, ["state"])
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert rig.calls() == [port("state", "state", dry=True), port("state", "state")]
    assert not rig.progress.exists()
    assert done.stdout.splitlines()[-1] == "port-back: result=ok families=state"


@needs_node
def test_a_failed_port_keeps_both_marks_and_the_next_start_ports_only_the_rest(tmp_path):
    rig = Rig(tmp_path, ["state", "agent"], ported=True)
    done = rig.run(FAKE_FAIL="agent")
    assert done.returncode == 1
    assert "port-back: result=failed reason=port-agent" in done.stderr
    assert rig.progress.read_text() == "agent\n"
    assert rig.ported.exists()
    rig.log.write_text("")
    done = rig.run()
    assert done.returncode == 0, done.stderr
    assert rig.calls() == [port("agent", "agent", dry=True), port("agent", "agent")]
    assert not rig.progress.exists()
    assert not rig.ported.exists()


@needs_node
def test_a_failed_dry_run_ports_nothing_and_keeps_the_marks(tmp_path):
    rig = Rig(tmp_path, ["state", "agent"], ported=True)
    done = rig.run(FAKE_FAIL="state dry")
    assert done.returncode == 1
    assert "port-back: result=failed reason=dry-run-state" in done.stderr
    assert rig.calls() == [port("state", "agent,state", dry=True)]
    assert rig.progress.read_text() == "state\nagent\n"
    assert rig.ported.exists()


def test_the_marker_without_the_progress_mark_fails_and_guesses_no_family(tmp_path):
    rig = Rig(tmp_path, ported=True)
    done = rig.run()
    assert done.returncode == 1
    assert "port-back: result=failed reason=no-progress" in done.stderr
    assert rig.calls() == []
    assert rig.ported.exists()


def test_an_unknown_family_in_the_progress_mark_fails(tmp_path):
    rig = Rig(tmp_path, ["state", "plugins"])
    done = rig.run()
    assert done.returncode == 1
    assert "port-back: result=failed reason=bad-progress" in done.stderr
    assert rig.calls() == []


def test_port_back_runs_after_recover_lock_and_right_before_doctor():
    names = [c["name"] for c in pod()["initContainers"]]
    assert names.index("recover-lock") < names.index("port-back") == names.index("doctor") - 1
    step = container("port-back")
    assert step["command"] == ["sh", "/scripts/database-back.sh"]
    env = values(step)
    assert env["CONFIG_SRC"] == "/home/node/config/openclaw-port-back.json"
    assert env["IDENTITY"] == "/home/node/config/identity-scopes.json"
    assert env["PROGRESS"] == PROGRESS
    assert env["PORTED"] == PORTED
    assert env["OPENCLAW_CONFIG_PATH"] == "/tmp/port-back/openclaw.json"
    assert "OPENCLAW_CONFIG_READONLY" not in env
    mounts = {m["mountPath"]: m.get("readOnly", False) for m in step["volumeMounts"]}
    assert mounts == {"/home/node/data": False, "/vault": True, "/home/node/config": True,
                      "/scripts": True, "/tmp": False}


def dsn(spec):
    return {c["name"]: e["valueFrom"]["secretKeyRef"]
            for c in spec.get("initContainers", []) + spec["containers"]
            for e in c.get("env", []) if e["name"] == "OPENCLAW_DATABASE_DSN"}


def test_only_port_back_and_recover_lock_get_the_dsn_and_no_other_gateway_has_it():
    key = {"name": "openclaw-infra-pg-app", "key": "uri", "optional": True}
    assert dsn(pod()) == {"port-back": key, "recover-lock": key}
    others = [p for p in AGENTS.glob("*/agent/app/deployment.yaml") if p.parts[-4] != "infra"]
    assert others
    for path in others:
        text = path.read_text()
        assert "OPENCLAW_DATABASE_DSN" not in text, path
        assert "openclaw-infra-pg" not in text, path


def test_the_port_back_config_is_the_gateway_config_with_the_database_of_phase_4():
    gateway = json.loads((AGENT / "config/openclaw.json").read_text())
    back = json.loads((AGENT / "config/openclaw-port-back.json").read_text())
    assert "database" not in gateway
    assert back.pop("database") == DATABASE
    assert back == gateway


def test_the_script_and_the_config_are_in_the_config_maps_of_the_pod():
    kustomization = yaml.safe_load((AGENT / "app/kustomization.yaml").read_text())
    files = {g["name"]: g.get("files", []) for g in kustomization["configMapGenerator"]}
    assert "database-back.sh=../../../shared/scripts/database-back.sh" in files["agent-scripts"]
    assert "openclaw-port-back.json=../config/openclaw-port-back.json" in files["agent-config"]


def test_the_gateway_pod_reaches_its_database_cluster_on_5432():
    docs = [d for d in yaml.safe_load_all((AGENT / "app/networkpolicy.yaml").read_text()) if d]
    gateway = {"app.kubernetes.io/name": "agent"}
    (policy,) = [d for d in docs
                 if d["spec"].get("endpointSelector", {}).get("matchLabels") == gateway]
    rule = {
        "toEndpoints": [{"matchLabels": {
            "io.kubernetes.pod.namespace": "agents-infra",
            "cnpg.io/cluster": "openclaw-infra-pg",
            "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}",
        }}],
        "toPorts": [{"ports": [{"port": "5432", "protocol": "TCP"}]}],
    }
    assert rule in policy["spec"]["egress"]


@needs_node
def test_each_family_line_names_the_family_not_the_mark(tmp_path):
    # put_list once set the f of the loop to the path of the progress mark.
    rig = Rig(tmp_path, ["state", "agent"], ported=True)
    done = rig.run()
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    for family in ("state", "agent"):
        assert f"port-back: family={family} to=sqlite result=ok" in lines, lines
    assert ".tnwks-database-port" not in done.stdout


@needs_node
def test_the_mode_config_writes_the_copy_of_the_listed_families_and_ports_nothing(tmp_path):
    rig = Rig(tmp_path, ["agent"])
    done = rig.run("config")
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["port-back: config families=agent"]
    assert rig.calls() == []
    database = json.loads(rig.copy.read_text())["database"]
    assert database["families"] == {"agent": {"engine": "postgres"}}
    assert database["postgres"] == DATABASE["postgres"]
    assert (rig.copy.parent / "identity-scopes.json").exists()
    assert rig.progress.read_text() == "agent\n"


def test_the_mode_config_with_no_mark_fails(tmp_path):
    rig = Rig(tmp_path)
    done = rig.run("config")
    assert done.returncode == 1
    assert "port-back: result=failed reason=not-ported" in done.stderr
    assert not rig.copy.exists()


def test_the_mode_config_with_a_mark_and_no_dsn_fails(tmp_path):
    rig = Rig(tmp_path, ["state"])
    done = rig.run("config", OPENCLAW_DATABASE_DSN="")
    assert done.returncode == 1
    assert "port-back: result=failed reason=no-dsn" in done.stderr
    assert not rig.copy.exists()


def test_an_unknown_mode_fails(tmp_path):
    rig = Rig(tmp_path, ["state"])
    done = rig.run("ports")
    assert done.returncode == 1
    assert "port-back: result=failed reason=mode-ports" in done.stderr


def lock_step(tmp: Path) -> str:
    """The script of the rendered recover-lock of infra on the paths of the
    test; recover-lock.sh is replaced by a line that names its config."""
    script = container("recover-lock")["command"][2]
    identity = tmp / "identity-scopes.json"
    identity.write_text("{}\n")
    for old, new in (("exec sh /scripts/recover-lock.sh", 'echo "lock $OPENCLAW_CONFIG_PATH"'),
                     ("/scripts/database-back.sh", str(SCRIPT)),
                     ("/home/node/data/", f"{tmp}/state/"),
                     ("/tmp/recover-lock/", f"{tmp}/recover-lock/"),
                     ("/home/node/config/openclaw-port-back.json",
                      str(AGENT / "config/openclaw-port-back.json")),
                     ("/home/node/config/identity-scopes.json", str(identity))):
        assert old in script, old
        script = script.replace(old, new)
    return script


def run_lock(tmp: Path, **extra) -> subprocess.CompletedProcess:
    env = dict(os.environ, OPENCLAW_CONFIG_PATH="/home/node/config/openclaw.json",
               OPENCLAW_DATABASE_DSN="set-by-the-test")
    return subprocess.run(["sh", "-c", lock_step(tmp)], env={**env, **extra},
                          capture_output=True, text=True, timeout=60, check=False)


def test_recover_lock_reads_the_gateway_key_with_no_mark(tmp_path):
    Rig(tmp_path)
    done = run_lock(tmp_path)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["recover-lock config=gateway",
                                        "lock /home/node/config/openclaw.json"]


@needs_node
@pytest.mark.parametrize(("progress", "ported", "families"), [
    (["state", "agent"], True, {"state", "agent"}),
    (["agent"], False, {"agent"}),
])
def test_recover_lock_reads_the_config_of_port_back_while_a_mark_is_there(
        tmp_path, progress, ported, families):
    rig = Rig(tmp_path, progress, ported=ported)
    done = run_lock(tmp_path)
    assert done.returncode == 0, done.stderr
    copy = tmp_path / "recover-lock/openclaw.json"
    assert done.stdout.splitlines() == [
        "recover-lock config=port-back",
        f"port-back: config families={','.join(progress)}",
        f"lock {copy}",
    ]
    assert set(json.loads(copy.read_text())["database"]["families"]) == families
    assert rig.progress.read_text() == "".join(f"{f}\n" for f in progress)
    assert rig.ported.exists() == ported


@needs_node
def test_recover_lock_in_the_done_state_reads_the_connection_with_no_override(tmp_path):
    # Port-back ported every family back and wrote the progress mark empty, but
    # stopped before it removed the marks. config then writes the gateway key
    # plus the connection, with no families: on it the product reads the SQLite
    # stores, where every store is by then, as on the gateway key.
    rig = Rig(tmp_path, [], ported=True)
    done = run_lock(tmp_path)
    assert done.returncode == 0, done.stderr
    copy = tmp_path / "recover-lock/openclaw.json"
    assert done.stdout.splitlines() == [
        "recover-lock config=port-back",
        "port-back: config families=",
        f"lock {copy}",
    ]
    written = json.loads(copy.read_text())
    assert written.pop("database") == {"postgres": DATABASE["postgres"]}
    assert written == json.loads((AGENT / "config/openclaw.json").read_text())
    assert marks(rig) == ("", True)
    # The next port-back ports nothing and removes both marks.
    back = rig.run()
    assert back.returncode == 0, back.stderr
    assert back.stdout.splitlines()[-1] == "port-back: result=ok families="
    assert rig.calls() == []
    assert marks(rig) == (None, False)


@pytest.mark.parametrize(("progress", "extra", "reason"), [
    (None, {}, "no-progress"),
    (["state"], {"OPENCLAW_DATABASE_DSN": ""}, "no-dsn"),
])
def test_recover_lock_stops_before_the_script_when_the_config_of_port_back_fails(
        tmp_path, progress, extra, reason):
    Rig(tmp_path, progress, ported=True)
    done = run_lock(tmp_path, **extra)
    assert done.returncode == 1
    assert f"port-back: result=failed reason={reason}" in done.stderr
    assert not [x for x in done.stdout.splitlines() if x.startswith("lock ")], done.stdout
