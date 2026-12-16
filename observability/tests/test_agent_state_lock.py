"""The state of an agent pod with OpenClaw 2026.11.10 (docs/apps/agent-platform.md,
"A start of the agent pod" and "The pilot agent"): the sticky bit on the root
of the state volume, and the lock step, which recovers the state lock of an
earlier pod that did not stop cleanly.

The lock test starts the product of the agent image (deployment.yaml, by
digest) with the config of the pilot in docker "pods": a container per pod
that holds its PID namespace and its host name, joined by each container of
that pod, as with shareProcessNamespace. It needs Docker: without it the
test is skipped, except in CI, where it fails.
"""

import json
import shlex
import shutil
import subprocess
import time
import uuid
import warnings
from pathlib import Path

import pytest
import test_household_native_browser as household_lab
import test_infra_native_browser as infra_lab
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
NAMES = ["infra", "household"]
SCRIPT = AGENTS / "shared/scripts/recover-lock.sh"
LAB_CONFIG = Path(__file__).parent / "lock-lab/openclaw.json"
PROVISIONER = ROOT / "kubernetes/apps/kube-system/local-path-provisioner"


def deployment(agent: str) -> dict:
    (doc,) = [d for d in yaml.safe_load_all((AGENTS / agent / "agent/app/deployment.yaml").read_text()) if d]
    return doc


def pod(agent: str) -> dict:
    return deployment(agent)["spec"]["template"]["spec"]


def init(spec: dict, name: str) -> dict:
    (only,) = [c for c in spec["initContainers"] if c["name"] == name]
    return only


@pytest.mark.parametrize("agent", NAMES)
def test_the_lock_step_runs_before_doctor_with_no_secret(agent):
    spec = pod(agent)
    names = [c["name"] for c in spec["initContainers"]]
    assert names.index("archive") < names.index("recover-lock") < names.index("doctor")
    step = init(spec, "recover-lock")
    assert step["command"] == ["sh", "/scripts/recover-lock.sh"]
    assert step["image"] == init(spec, "doctor")["image"]
    assert "envFrom" not in step
    assert all("valueFrom" not in e for e in step["env"])
    env = {e["name"]: e["value"] for e in step["env"]}
    assert env["OPENCLAW_STATE_DIR"] == "/home/node/data/state"
    mounts = {m["name"]: m for m in step["volumeMounts"]}
    # The volume at its root, as the gateway has it (no subPath on local-path).
    assert mounts["state"] == {"name": "state", "mountPath": "/home/node/data"}
    assert mounts["scripts"]["readOnly"] and mounts["config"]["readOnly"]


@pytest.mark.parametrize("agent", NAMES)
def test_the_pod_lets_the_gateway_give_its_lock_back(agent):
    doc = deployment(agent)
    spec = doc["spec"]["template"]["spec"]
    # The gateway drains work for up to 330 s after SIGTERM, then has a
    # margin of 5 s to exit; a SIGKILL before that leaves the lock.
    assert spec["terminationGracePeriodSeconds"] >= 335
    # One PID namespace: the product sees the end of a gateway of this pod.
    assert spec["shareProcessNamespace"] is True
    assert doc["spec"]["strategy"]["type"] == "Recreate"
    assert spec["nodeSelector"] == sticky_job()["spec"]["template"]["spec"]["nodeSelector"]


@pytest.mark.parametrize("agent", NAMES)
def test_the_scripts_have_the_lock_step_and_the_pod_waits_for_the_sticky_bit(agent):
    files = next(g for g in yaml.safe_load((AGENTS / agent / "agent/app/kustomization.yaml").read_text())
                 ["configMapGenerator"] if g["name"] == "agent-scripts")["files"]
    (entry,) = [f for f in files if f.startswith("recover-lock.sh=")]
    assert (AGENTS / agent / "agent/app" / entry.split("=", 1)[1]).resolve() == SCRIPT
    (ks,) = [d for d in yaml.safe_load_all((AGENTS / agent / "agent/ks.yaml").read_text()) if d]
    assert {"name": "local-path-agent-state"} in ks["spec"]["dependsOn"]


def sticky_job() -> dict:
    (doc,) = [d for d in yaml.safe_load_all((PROVISIONER / "agent-state/job.yaml").read_text()) if d]
    return doc


def test_the_sticky_bit_reaches_each_agent_state_volume():
    job = sticky_job()
    spec = job["spec"]["template"]["spec"]
    (volume,) = spec["volumes"]
    root = volume["hostPath"]["path"]
    # The root of the default class on that node.
    (release,) = [d for d in yaml.safe_load_all((PROVISIONER / "app/helmrelease.yaml").read_text()) if d]
    values = release["spec"]["values"]
    paths = {e["node"]: e["paths"] for e in values["storageClassConfigs"]["local-path"]["nodePathMap"]}
    assert paths[spec["nodeSelector"]["kubernetes.io/hostname"]] == [root]
    (container,) = spec["containers"]
    script = container["command"][-1]
    assert ("for d in /storage/pvc-*_agents-*_agent-state /storage/pvc-*_agents-*_agent-state-move; do"
            in script) and 'chmod +t "$d"' in script
    assert container["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    assert spec["automountServiceAccountToken"] is False
    # New volumes: the setup script of the provisioner.
    setup = values["configmap"]["setup"]
    assert ('*/pvc-*_agents-*_agent-state|*/pvc-*_agents-*_agent-state-move) chmod 1777 "${absolutePath}" ;;'
            in setup)
    # Flux recreates the Job on a change (it is immutable), and waits for it.
    docs = [d for d in yaml.safe_load_all((PROVISIONER / "ks.yaml").read_text()) if d]
    (ks,) = [d for d in docs if d["metadata"]["name"] == "local-path-agent-state"]
    assert ks["spec"]["force"] is True and ks["spec"]["wait"] is True


def test_the_volume_names_match_the_glob():
    """The provisioner names a directory pvc-<uid>_<namespace>_<claim>."""
    import fnmatch

    assert fnmatch.fnmatch("pvc-ccc14215-9707-4514-9bfe-d882cfc44942_agents-pilot_agent-state",
                           "pvc-*_agents-*_agent-state")
    assert not fnmatch.fnmatch("pvc-1f33eb71-00a3-4274-abcb-6b4c761f73d9_agents-finance_openshell-data-openshell-0",
                               "pvc-*_agents-*_agent-state")


# The lock test

ENV = {
    "OPENCLAW_STATE_DIR": "/home/node/data/state", "OPENCLAW_CONFIG_PATH": "/home/node/config/openclaw.json",
    "OPENCLAW_CONFIG_READONLY": "1", "XDG_CACHE_HOME": "/home/node/data/state/.cache",
    "OPENCLAW_NO_AUTO_UPDATE": "1", "DO_NOT_TRACK": "1", "OPENCLAW_OFFLINE": "1",
    "OPENCLAW_GATEWAY_TOKEN": "lab-gateway-token-0123456789", "LITELLM_API_KEY": "lab", "BRAVE_API_KEY": "lab",
    "TELEGRAM_BOT_TOKEN": "123456:lab", "TELEGRAM_ALLOW_FROM": "1",
}


class Lab:
    def __init__(self, tool: str, base: Path, image: str):
        self.tool, self.base, self.image = tool, base, image
        self.names: list[str] = []
        self.env = [a for k, v in ENV.items() for a in ("-e", f"{k}={v}")]
        self.mounts = ["-v", f"{base}/data:/home/node/data", "-v", f"{base}/cfg:/home/node/config:ro",
                       "-v", f"{base}/scripts:/scripts:ro", "--tmpfs", "/tmp:uid=1000,gid=1000,mode=2700",
                       "--tmpfs", "/home/node/.config:uid=1000,gid=1000"]

    def docker(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        result = subprocess.run([self.tool, *args], capture_output=True, text=True, timeout=600, check=False)
        if check:
            assert result.returncode == 0, (result.stdout + result.stderr)[-3000:]
        return result

    def pod(self, name: str) -> str:
        self.names.append(name)
        self.docker("run", "-d", "--quiet", "--name", name, "--hostname", name, "--network", "none",
                    "--entrypoint", "sleep", self.image, "infinity")
        return name

    def in_pod(self, pod: str) -> list[str]:
        return ["--pid", f"container:{pod}", "--hostname", pod, "--network", "none", "--cap-drop", "ALL"]

    def gateway(self, pod: str) -> str:
        name = f"{pod}-gateway"
        self.names.append(name)
        self.docker("run", "-d", "--quiet", "--name", name, *self.in_pod(pod), *self.env, *self.mounts, self.image)
        probe = ("require('http').get('http://127.0.0.1:18789/healthz', r => process.exit(r.statusCode < 400 ? 0 : 1))"
                 ".on('error', () => process.exit(1))")
        deadline = time.monotonic() + 240
        while self.docker("exec", name, "node", "-e", probe, check=False).returncode != 0:
            assert time.monotonic() < deadline, self.docker("logs", name, check=False).stderr[-3000:]
            time.sleep(3)
        return name

    def kill(self, name: str) -> None:
        self.docker("kill", "--signal", "KILL", name)
        self.docker("rm", name)

    def step(self, pod: str) -> list[str]:
        result = self.docker("run", "--rm", *self.in_pod(pod), *self.env, *self.mounts,
                             "--entrypoint", "sh", self.image, "/scripts/recover-lock.sh", check=False)
        return [*(result.stdout + result.stderr).splitlines(), f"exit={result.returncode}"]

    def clean(self) -> None:
        for name in reversed(self.names):
            self.docker("rm", "-f", name, check=False)


@pytest.fixture
def lab():
    tool = docker()
    base = scratch()
    for sub, mode in (("data", 0o1777), ("cfg", 0o755), ("scripts", 0o755)):
        (base / sub).mkdir()
        (base / sub).chmod(mode)
    # The config of the pilot as it ran (the pilot is removed; its config is
    # kept here as the fixture of the lab), with the image of the household.
    shutil.copy(LAB_CONFIG, base / "cfg/openclaw.json")
    shutil.copy(SCRIPT, base / "scripts/recover-lock.sh")
    for path in (base / "cfg/openclaw.json", base / "scripts/recover-lock.sh"):
        path.chmod(0o644)
    lab = Lab(tool, base, init(pod("household"), "recover-lock")["image"])
    try:
        yield lab
    finally:
        lab.clean()


def test_the_lock_step_recovers_the_lock_of_a_dead_pod_only(lab):
    tag = uuid.uuid4().hex[:8]
    first = lab.pod(f"lock-a-{tag}")
    # A clean volume: nothing to do.
    assert lab.step(first)[-2:] == ["recover-lock result=none holders=0", "exit=0"]
    # A live gateway of another pod: it renews its lock, so the step waits
    # once and then refuses, and the gateway keeps running.
    gateway = lab.gateway(first)
    other = lab.pod(f"lock-b-{tag}")
    out = lab.step(other)
    assert out[-1] == "exit=1" and out[-2].startswith("recover-lock result=failed reason=renewed-"), out
    assert lab.docker("inspect", "-f", "{{.State.Running}}", gateway).stdout.strip() == "true"
    # The gateway of the first pod is killed: in the same pod, the step
    # leaves the lock to the product, which starts again.
    lab.kill(gateway)
    assert lab.step(first)[-2:] == ["recover-lock result=same-pod holders=3", "exit=0"]
    lab.kill(lab.gateway(first))
    # The pod is gone: the step of the next pod recovers the lock (after it
    # is 60 s old), and its gateway starts.
    lab.docker("rm", "-f", first)
    third = lab.pod(f"lock-c-{tag}")
    out = lab.step(third)
    assert out[-2:] == ["recover-lock result=recovered holders=3", "exit=0"], out
    lab.gateway(third)



# The replies of the product (gateway recover-lock --json): a reply that
# succeeds has present, holders and confirmation, and no ok field; a reply
# that fails has ok false and an error. A fake product answers each call of
# the script with LAB_REPLY.
ANCHOR = "PostgreSQL Gateway recovery requires its original anchor"


def fake_step(reply: str) -> list[str]:
    base = scratch()
    (base / "openclaw.mjs").write_text("process.stdout.write(process.env.LAB_REPLY ?? '');\n")
    (base / "recover-lock.sh").write_text(SCRIPT.read_text())
    for path in base.iterdir():
        path.chmod(0o644)
    base.chmod(0o755)
    image = init(pod("household"), "recover-lock")["image"]
    result = subprocess.run([docker(), "run", "--rm", "--network", "none", "--user", "1000:1000",
                             "-e", f"LAB_REPLY={reply}",
                             "-v", f"{base / 'openclaw.mjs'}:/app/openclaw.mjs:ro",
                             "-v", f"{base / 'recover-lock.sh'}:/scripts/recover-lock.sh:ro",
                             "--entrypoint", "sh", image, "/scripts/recover-lock.sh"],
                            capture_output=True, text=True, timeout=300, check=False)
    return [*(result.stdout + result.stderr).splitlines(), f"exit={result.returncode}"]


def test_the_script_reads_a_reply_with_no_lock_as_none():
    out = fake_step(json.dumps({"present": False, "holders": [], "confirmation": "0" * 64}))
    assert out[-2:] == ["recover-lock result=none holders=0", "exit=0"], out


@pytest.mark.parametrize("reply", [
    {"ok": False, "error": {"type": "cli_error", "message": ANCHOR}},
    {"error": {"type": "cli_error", "message": ANCHOR}},
])
def test_the_script_fails_on_a_reply_with_an_error_and_logs_its_message(reply):
    out = fake_step(json.dumps(reply))
    assert out[-1] == "exit=1", out
    assert "recover-lock result=failed reason=unreadable" in out, out
    assert f"recover-lock error={json.dumps(ANCHOR)}" in out, out


def test_the_script_fails_on_ok_false_with_no_error():
    out = fake_step(json.dumps({"ok": False}))
    assert out[-1] == "exit=1", out
    assert "recover-lock result=failed reason=unreadable" in out, out


def test_the_script_logs_the_message_on_one_line_of_300_characters():
    message = "a\nb " + "x" * 1000
    out = fake_step(json.dumps({"ok": False, "error": {"type": "cli_error", "message": message}}))
    (line,) = [x for x in out if x.startswith("recover-lock error=")]
    assert json.loads(line.removeprefix("recover-lock error=")) == ("a b " + "x" * 1000)[:300]
    assert out[-1] == "exit=1", out


@pytest.mark.parametrize("reply", ["", "not json", '{"present": tr'])
def test_the_script_fails_on_a_reply_it_can_not_read(reply):
    out = fake_step(reply)
    assert out[-2:] == ["recover-lock result=failed reason=unreadable", "exit=1"], out


# The real product of each gateway that runs the script, with the step as git
# has it (its command and env: on infra after phase 4, the wrapper that reads
# the port key until the marker exists), on a state seeded by the doctor from
# the config without its database key, as before phase 4. The step must end
# with none and log no error, so the script that fails on an error can not stop
# a gateway. A probe in place of the script, run by the same command, prints
# the config that the step reads and the raw reply of the product on it. The
# data volume is private as in the pod (tmpfs of uid 1000, mode 0700); the lab
# has no network, so a doctor can not reach npm. The output goes to the
# warnings summary (LAB lock), through xdist.
GATEWAYS = {"infra": infra_lab, "household": household_lab}
PROBE = ('echo "config-path=$OPENCLAW_CONFIG_PATH"; echo RAW-BEGIN; '
         "node /app/openclaw.mjs gateway recover-lock --json 2> /dev/null; echo; echo RAW-END\n")


def parsed(text: str) -> dict:
    try:
        return json.loads(text)
    except ValueError:
        return {"unreadable": text}


def between(out: str, start: str, end: str) -> str:
    return out.split(start, 1)[-1].split(end, 1)[0]


def seed_dir(config: Path) -> Path:
    """The config of the gateway without its database key."""
    seed = scratch()
    for path in config.iterdir():
        if path.is_file():
            (seed / path.name).write_text(path.read_text())
    data = json.loads((config / "openclaw.json").read_text())
    data.pop("database", None)
    (seed / "openclaw.json").write_text(json.dumps(data))
    for path in seed.iterdir():
        path.chmod(0o644)
    seed.chmod(0o755)
    return seed


@pytest.mark.parametrize("name", list(GATEWAYS))
def test_the_lock_step_of_the_gateway_ends_with_none_and_no_error(name):
    gateway = GATEWAYS[name]
    step = gateway.container("recover-lock")
    config = gateway.config_dir()
    probe = scratch()
    (probe / "recover-lock.sh").write_text(PROBE)
    (probe / "recover-lock.sh").chmod(0o644)
    probe.chmod(0o755)
    run = shlex.join(step["command"])
    command = (
        "mkdir -p -m 0700 /home/node/data/state /tmp/seed; cp /seed/* /tmp/seed/; "
        "(unset OPENCLAW_CONFIG_READONLY; export OPENCLAW_CONFIG_PATH=/tmp/seed/openclaw.json; "
        "node /app/openclaw.mjs doctor --fix --non-interactive; echo seed-doctor-exit=$?); "
        "echo SEED-STORES; find /home/node/data -name '*.sqlite' | sort; echo SEED-END; "
        f"echo STEP-BEGIN; {run}; echo step-exit=$?; echo STEP-END; "
        f"echo PROBE-BEGIN; {run.replace('/scripts/', '/probe/')}; echo PROBE-END")
    args = [docker(), "run", "--rm", "--quiet", "--network", "none", "--user", "1000:1000",
            "--tmpfs", "/home/node/data:uid=1000,gid=1000,mode=0700",
            "--tmpfs", "/tmp:mode=1777", "-v", f"{seed_dir(config)}:/seed:ro",
            "-v", f"{config}:/home/node/config:ro", "-v", f"{SCRIPT.parent}:/scripts:ro",
            "-v", f"{probe}:/probe:ro"]
    for e in step.get("env", []):
        if "value" in e:
            args += ["-e", f"{e['name']}={e['value']}"]
    for k, v in gateway.lab_env().items():
        args += ["-e", f"{k}={v}"]
    result = subprocess.run([*args, "--entrypoint", "sh", step["image"], "-c", command],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            timeout=900, check=False)
    out = result.stdout
    seed = out.split("SEED-STORES", 1)[0]
    stores = [x for x in between(out, "SEED-STORES\n", "SEED-END").splitlines() if x]
    step_out = between(out, "STEP-BEGIN\n", "STEP-END")
    probe_out = between(out, "PROBE-BEGIN\n", "PROBE-END")
    path = [x for x in probe_out.splitlines() if x.startswith("config-path=")]
    raw = between(probe_out, "RAW-BEGIN\n", "RAW-END").strip()
    marks = [x for x in out.splitlines() if x.startswith("seed-doctor-exit=")]
    warnings.warn(f"LAB lock {name} stores={stores} {marks}", stacklevel=1)
    warnings.warn(f"LAB lock {name} step\n{step_out}", stacklevel=1)
    warnings.warn(f"LAB lock {name} raw {path}\n{raw}", stacklevel=1)
    assert stores, seed[-4000:]
    assert "step-exit=0" in step_out and "recover-lock result=none" in step_out, step_out
    assert "recover-lock error=" not in step_out, step_out
    got = parsed(raw)
    assert "present" in got and "error" not in got, raw
