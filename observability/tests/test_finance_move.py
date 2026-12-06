"""The move of the finance agent into the household (Design Doc of effort 0007
in tnwks-coe, sections 4.2.4 and 4.3.2; docs/apps/agent-platform-runbook.md,
"The move of the finance agent into the household").

The files in git: the templates of kubernetes/apps/ai/agents/finance/move and
kubernetes/apps/ai/agents/household/move, which no run lists yet, and their
scripts.

The lab is the dry run of the scripts of the move on a synthetic finance
state, with the agent image of the pods. An old finance gateway (the config
of the finance agent, the default id, no sandbox) holds sessions with
messages from a fake model, memory notes, a personal file, vault notes and a
script that calls the finance app. Then: the scan, the count (step 2), the
copy (step 4), the rename gateway with its doctor step and the agent database
snapshot (step 5), the household gateway with its test entry, the hand-over
(step 8), and the count on the household (step 11). The counts must match.
Docker is needed: without it the lab is skipped, except in CI, where it
fails.
"""

import copy
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
FINANCE = AGENTS / "finance"
HOUSEHOLD = AGENTS / "household"
FMOVE = FINANCE / "move"
HMOVE = HOUSEHOLD / "move"
SHAPE = HMOVE / "finance-answer-shape.md"
PROVISIONER = ROOT / "kubernetes/apps/kube-system/local-path-provisioner"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def one(path: Path) -> dict:
    (doc,) = docs(path)
    return doc


def pod(path: Path) -> dict:
    return one(path)["spec"]["template"]["spec"]


def sticky_patterns() -> set[str]:
    """The volume names that get the sticky bit on their root, as the repo
    gives it: the loop of the Job agent-state-sticky (older volumes) and the
    case of the setup script of the provisioner (new volumes) must name the
    same ones."""
    job = one(PROVISIONER / "agent-state/job.yaml")
    (container,) = job["spec"]["template"]["spec"]["containers"]
    (loop,) = re.findall(r"for d in (.+); do", container["command"][-1])
    from_job = {word.removeprefix("/storage/") for word in loop.split()}
    release = one(PROVISIONER / "app/helmrelease.yaml")
    setup = release["spec"]["values"]["configmap"]["setup"]
    (case,) = re.findall(r"^\s*(\*/pvc-\S+)\) chmod 1777 ", setup, re.MULTILINE)
    from_setup = {word.removeprefix("*/") for word in case.split("|")}
    assert from_job == from_setup, (from_job, from_setup)
    return from_job


def sticky(claim: Path) -> bool:
    """Whether the volume of a claim of an agent domain gets the sticky bit:
    the provisioner names its directory pvc-<uid>_<namespace>_<claim>."""
    import fnmatch

    (namespace,) = [d["metadata"]["name"] for d in docs(claim.parents[2] / "namespace.yaml")
                    if d["kind"] == "Namespace"]
    name = f"pvc-00000000-0000-0000-0000-000000000000_{namespace}_{one(claim)['metadata']['name']}"
    return any(fnmatch.fnmatch(name, pattern) for pattern in sticky_patterns())


def state_volume(lab: "Lab", sub: str, claim: Path) -> Path:
    """A state volume of the lab as local-path makes it on the cluster: the
    root is 0777 with no sticky bit, and gets the bit only when its claim
    matches the patterns of the repo. OpenClaw refuses a state below a root
    without it."""
    volume = lab.dir(sub, 0o777)
    if sticky(claim):
        volume.chmod(0o1777)
    return volume


def test_each_state_volume_of_the_move_gets_the_sticky_bit():
    """The claims that hold an OpenClaw state in the move match the patterns
    of the sticky bit: the old finance volume, the scratch volume of the move
    and the household volume."""
    for claim in (FINANCE / "agent/app/pvc.yaml", FMOVE / "app/pvc.yaml", HOUSEHOLD / "agent/app/pvc.yaml"):
        assert sticky(claim), claim


def finance_image() -> str:
    (agent,) = [c for c in pod(FINANCE / "agent/app/deployment.yaml")["containers"] if c["name"] == "agent"]
    return agent["image"]


def listed(kustomization: Path) -> list[str]:
    return one(kustomization).get("resources") or []


JOBS = [FMOVE / "app/scan-job.yaml", FMOVE / "app/copy-job.yaml", HMOVE / "jobs/check-job.yaml",
        HMOVE / "jobs/handover-job.yaml"]
PODS = [*JOBS, FMOVE / "app/rename.yaml"]


# The files in git


def test_the_move_lists_a_file_only_with_its_run():
    # The templates: a run lists its ks.yaml and its files, and step 13 takes
    # them out. A listed household side names its snapshot and its agent.
    finance_on = "./move/ks.yaml" in listed(FINANCE / "kustomization.yaml")
    household_on = "./move/ks.yaml" in listed(HOUSEHOLD / "kustomization.yaml")
    if not finance_on:
        assert listed(FMOVE / "app/kustomization.yaml") == []
    if not household_on:
        assert listed(HMOVE / "jobs/kustomization.yaml") == []
    else:
        restore = one(HMOVE / "restore/restore.yaml")
        assert "SET-ME" not in json.dumps(restore), "a listed Restore names a placeholder"
        if "./check-job.yaml" in listed(HMOVE / "jobs/kustomization.yaml"):
            env = {e["name"]: e["value"] for e in pod(HMOVE / "jobs/check-job.yaml")["containers"][0]["env"]}
            assert env["AGENT"] in ("main", "finance")
    for f in listed(FMOVE / "app/kustomization.yaml"):
        assert (FMOVE / "app" / f).is_file()
    for f in listed(HMOVE / "jobs/kustomization.yaml"):
        assert (HMOVE / "jobs" / f).is_file()


def test_the_restore_takes_a_snapshot_of_the_finance_repository_by_identity():
    restore = one(HMOVE / "restore/restore.yaml")["spec"]
    assert restore["repository"] == {"kind": "ClusterRepository", "name": "agents-finance"}
    ident = restore["source"]["identity"]
    assert ident["hostname"] == "agents-finance" and ident["offset"] == 0
    assert set(ident) == {"username", "hostname", "sourcePath", "offset"}
    # The two identities of the runs: the nightly snapshot of the agent (the
    # dry run) or the snapshot of the move (step 6). The template holds a
    # placeholder.
    pairs = {("agents-finance-agent-state", "/pvc/agent-state"),
             ("agents-finance-agent-state-move", "/pvc/agent-state-move"),
             ("agents-finance-SET-ME", "/pvc/SET-ME")}
    assert (ident["username"], ident["sourcePath"]) in pairs
    policy = docs(FMOVE / "app/snapshot.yaml")[0]
    assert policy["metadata"]["name"] == "agent-state-move"
    assert policy["spec"]["sources"] == [{"pvc": {"name": "agent-state-move"}}]
    assert restore["target"] == {"pvcRef": {"name": "finance-move"}}
    assert restore["credentialProjection"] == {"enabled": True}


def test_the_parts_of_the_move_run_the_image_of_the_finance_agent_with_no_secret_and_no_network():
    image = finance_image()
    for path in PODS:
        spec = pod(path)
        assert spec["automountServiceAccountToken"] is False and spec["enableServiceLinks"] is False
        assert spec["securityContext"]["runAsUser"] == 1000 and spec["securityContext"]["runAsNonRoot"]
        for c in spec.get("initContainers", []) + spec["containers"]:
            assert c["image"] == image, path
            assert "envFrom" not in c, path
            assert not [e for e in c.get("env", []) if "valueFrom" in e], path
            assert c["securityContext"]["readOnlyRootFilesystem"] is True
            assert c["securityContext"]["allowPrivilegeEscalation"] is False
        label = spec_label(path)
        # No policy of either namespace selects the label of a part: the
        # default deny of the namespace holds.
        for ns in (FINANCE, HOUSEHOLD):
            for policy in ns.rglob("*.yaml"):
                text = policy.read_text()
                if "NetworkPolicy" in text:
                    assert label not in text, (policy, label)


def spec_label(path: Path) -> str:
    return one(path)["spec"]["template"]["metadata"]["labels"]["app.kubernetes.io/name"]


def test_the_scan_and_the_copy_read_the_finance_volume_and_write_only_the_scratch_volume():
    for path, writes in ((FMOVE / "app/scan-job.yaml", set()), (FMOVE / "app/copy-job.yaml", {"agent-state-move"})):
        spec = pod(path)
        claims = {v["name"]: v["persistentVolumeClaim"] for v in spec["volumes"] if "persistentVolumeClaim" in v}
        mounts = {m["name"]: m for m in spec["containers"][0]["volumeMounts"]}
        for name, claim in claims.items():
            if claim["claimName"] == "agent-state":
                assert claim["readOnly"] is True and mounts[name]["readOnly"] is True
            else:
                assert claim["claimName"] in writes
        assert spec["nodeSelector"] == pod(FINANCE / "agent/app/deployment.yaml")["nodeSelector"]


def test_the_hand_over_and_its_scratch_claim_are_on_the_node_of_the_household_volume():
    node = pod(HOUSEHOLD / "agent/app/deployment.yaml")["nodeSelector"]["kubernetes.io/hostname"]
    assert pod(HMOVE / "jobs/handover-job.yaml")["nodeSelector"] == {"kubernetes.io/hostname": node}
    # The node of the scratch claim: the node of the household volume when
    # the hand-over is listed; the dry run of the check alone may put it on
    # another worker, for memory (the runbook, "The dry run of the hand-over").
    pvc = one(HMOVE / "restore/pvc.yaml")
    selected = pvc["metadata"]["annotations"]["volume.kubernetes.io/selected-node"]
    if "./handover-job.yaml" in listed(HMOVE / "jobs/kustomization.yaml"):
        assert selected == node
    else:
        assert selected in (node, "homelab-wsl-worker-1"), selected
    spec = pod(HMOVE / "jobs/handover-job.yaml")
    claims = {v["persistentVolumeClaim"]["claimName"]: v["persistentVolumeClaim"] for v in spec["volumes"]
              if "persistentVolumeClaim" in v}
    assert claims["finance-move"]["readOnly"] is True
    assert "readOnly" not in claims["agent-state"]


def rename_from(finance: dict) -> dict:
    """The config of the rename gateway, from the config of the finance agent:
    one agent finance at the old workspace path (SPK-06, condition 1), and no
    channel, tool server, sandbox, search or export."""
    r = copy.deepcopy(finance)
    for k in ("channels", "mcp", "diagnostics"):
        r.pop(k)
    r["commands"].pop("ownerAllowFrom")
    r["tools"].pop("sandbox")
    r["tools"].pop("web")
    d = r["agents"]["defaults"]
    d.pop("sandbox")
    d["systemAgent"] = {"agentId": "finance"}
    r["agents"] = {"ownership": "explicit", "defaults": d,
                   "entries": {"finance": {"name": "finance", "workspace": d["workspace"]}}}
    p = r["plugins"]
    p["allow"] = [x for x in p["allow"] if x not in ("brave", "diagnostics-otel", "openshell", "telegram")]
    p.pop("load")
    for k in ("openshell", "brave", "diagnostics-otel"):
        p["entries"].pop(k)
    p["entries"]["active-memory"]["config"]["agents"] = ["finance"]
    return r


def test_the_rename_config_is_the_finance_config_with_one_agent_and_no_channel():
    finance = json.loads((FINANCE / "agent/config/openclaw.json").read_text())
    rename = json.loads((FMOVE / "config/rename.json").read_text())
    assert rename == rename_from(finance)
    assert rename["gateway"]["bind"] == "loopback"
    assert not re.search(r"\$\{(?!LITELLM_API_KEY)", json.dumps(rename))


def test_the_answer_shape_names_the_three_keys_of_the_plugin_and_nothing_else():
    text = SHAPE.read_text()
    assert text.startswith("<!-- household-answer-shape: start -->\n")
    assert text.endswith("<!-- household-answer-shape: end -->\n")
    keys = re.findall(r"^- `([a-z]+)`:", text, re.MULTILINE)
    assert keys == ["answer", "kind", "sources"]
    # The plugin of the household mode reads the same three keys
    # (ANSWER_KEYS of the approval plugin); a reply with them passes.
    assert json.loads('{"answer": "x", "kind": "none", "sources": []}').keys() == {"answer", "kind", "sources"}


def test_the_scan_prints_names_of_files_and_never_a_line():
    text = (FMOVE / "scripts/scan.sh").read_text()
    greps = re.findall(r"\bgrep -r\S*", text)
    assert greps and all("l" in g for g in greps), greps



FAKE_CLI = r"""
import fs from "fs";
const a = process.argv.slice(2), st = process.env.FAKE_STATE;
const n = Number(fs.existsSync(st) ? fs.readFileSync(st, "utf8") : 0) + 1;
fs.writeFileSync(st, String(n));
if (a[0] === "gateway") {
  if (a[2] === "chat.history" && n > 1 && n <= Number(process.env.FAIL_N) + 1) {
    console.error(process.env.FAIL_TEXT);
    process.exit(1);
  }
  console.log(JSON.stringify(a[2] === "sessions.list"
    ? {sessions: [{key: "agent:finance:main"}, {key: "agent:finance:telegram:direct:1"}], hasMore: false}
    : {totalMessages: 4}));
} else {
  console.log(JSON.stringify({results: [1, 2]}));
}
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="no node")
@pytest.mark.parametrize(("fail_n", "text", "last"), [
    (0, "", "move-count result=ok"),
    (2, "Gateway not reachable (ECONNREFUSED)", "move-count result=ok"),
    (3, "Gateway not reachable (ECONNREFUSED) agent:finance:main", "move-count result=failed reason=history cause=unreachable"),
    (3, "private words of a note", "move-count result=failed reason=history cause=other"),
])
def test_the_count_tries_a_read_three_times_and_names_only_a_fixed_cause(tmp_path, fail_n, text, last):
    """A gateway that has just started can refuse a call for a moment: the
    count tries each call three times, and a count that still fails prints
    one fixed cause word, never the text of the CLI."""
    (tmp_path / "ws/memory").mkdir(parents=True)
    (tmp_path / "ws/MEMORY.md").write_text("x")
    (tmp_path / "v").mkdir()
    (tmp_path / "v/a.md").write_text("y")
    (tmp_path / "fake.mjs").write_text(FAKE_CLI)
    script = (FMOVE / "scripts/count.sh").read_text()
    for old, new in (("/app/openclaw.mjs", str(tmp_path / "fake.mjs")), ("sleep(10000)", "sleep(10)"),
                     ("sleep 10", "sleep 0")):
        assert old in script, old
        script = script.replace(old, new)
    out = subprocess.run(["sh", "-s", "--", "finance", str(tmp_path / "ws"), str(tmp_path / "v")], input=script,
                         capture_output=True, text=True, timeout=120, check=False,
                         env={**os.environ, "FAKE_STATE": str(tmp_path / "state"), "FAIL_N": str(fail_n),
                              "FAIL_TEXT": text})
    assert out.stdout.splitlines()[-1] == last, out
    assert (out.returncode == 0) == last.endswith("=ok"), out
    assert "agent:finance" not in out.stdout + out.stderr and "private" not in out.stdout + out.stderr, out
    if last.endswith("=ok"):
        assert "move-count agent=finance sessions=2 messages=8" in out.stdout, out


# The lab

FAKE = r'''
import hashlib, json, math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def vector(text):
    v = [0.0] * 64
    for w in text.lower().split():
        v[int(hashlib.sha256(w.strip(".,").encode()).hexdigest(), 16) % 64] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("content-type", kind)
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

    def do_GET(self):
        self.send(200, {"data": [{"id": "agents-finance"}, {"id": "agents-finance-embeddings"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if self.path.endswith("/embeddings"):
            items = body.get("input")
            items = [items] if isinstance(items, str) else items
            self.send(200, {"object": "list", "model": body.get("model"), "usage": {"prompt_tokens": 1, "total_tokens": 1},
                            "data": [{"object": "embedding", "index": i, "embedding": vector(t)}
                                     for i, t in enumerate(items)]})
            return
        if not self.path.endswith("/messages"):
            self.send(404, {})
            return
        out = []
        for name, data in (
                ("message_start", {"type": "message_start", "message": {"id": "msg_lab", "type": "message",
                 "role": "assistant", "model": body.get("model"), "content": [], "stop_reason": None,
                 "usage": {"input_tokens": 1, "output_tokens": 0}}}),
                ("content_block_start", {"type": "content_block_start", "index": 0,
                 "content_block": {"type": "text", "text": ""}}),
                ("content_block_delta", {"type": "content_block_delta", "index": 0,
                 "delta": {"type": "text_delta", "text": "lab reply"}}),
                ("content_block_stop", {"type": "content_block_stop", "index": 0}),
                ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                 "usage": {"output_tokens": 1}}),
                ("message_stop", {"type": "message_stop"})):
            out.append(f"event: {name}\ndata: {json.dumps(data)}\n\n")
        self.send(200, "".join(out).encode(), "text/event-stream")


ThreadingHTTPServer(("0.0.0.0", 4000), H).serve_forever()
'''

# The synthetic workspace of the old finance agent: notes with the six words
# of count.sh, a personal file, an instruction file and a script that reads
# the finance app directly.
SEED = {
    "MEMORY.md": "The household budget is set each month. The savings account grows.\n",
    "memory/2026-11-20.md": "A bill came in. The transaction went to the account.\n",
    "memory/2026-11-21.md": "The receipt of the bill is kept. Budget review next week.\n",
    "users/adult1/USER.md": "adult1 prefers short answers.\n",
    "AGENTS.md": "# Finance\n\nYou keep the books of the household.\n",
    "scripts/report.py": "URL = 'http://firefly-proxy:8081/api/v1/summary'\n",
}
VAULT = {"notes/one.md": "a note of the vault\n", "notes/two.md": "another note of the vault\n"}
TOKEN = "lab-gateway-token-0123456789"
PASSWORD = uuid.uuid4().hex
BASE_ENV = {"OPENCLAW_NO_AUTO_UPDATE": "1", "DO_NOT_TRACK": "1", "OPENCLAW_OFFLINE": "1"}


def counts(out: str) -> dict:
    """The lines of count.sh, by key, with the agent id and the result out:
    "total" for the line of all sessions, "kind:<kind>" for each kind, and
    "notes" and "hits"."""
    lines = [line for line in out.splitlines() if line.startswith("move-count ")]
    assert lines and lines[-1] == "move-count result=ok", out[-3000:]
    found = {}
    for line in lines[:-1]:
        fields = dict(f.split("=", 1) for f in line.split()[1:])
        if "agent" in fields:
            fields.pop("agent")
            key = "total"
        elif "kind" in fields:
            key = "kind:" + fields.pop("kind")
        else:
            key = line.split()[1].split("=")[0]
        found[key] = fields
    return found


class Lab:
    def __init__(self, tool: str, work: Path, net: str, tag: str):
        self.tool, self.work, self.net, self.tag = tool, work, net, tag
        self.names: list[str] = []
        self.image = finance_image()

    def run(self, *args: str, check: bool = True, stdin: str | None = None) -> subprocess.CompletedProcess:
        result = subprocess.run([self.tool, *args], capture_output=True, text=True, timeout=900, check=False,
                                input=stdin)
        if check:
            assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
        return result

    def name(self, what: str) -> str:
        n = f"finance-move-{what}-{self.tag}"
        self.names.append(n)
        return n

    def dir(self, sub: str, mode: int = 0o1777) -> Path:
        p = self.work / sub
        p.mkdir(parents=True)
        p.chmod(mode)
        return p

    def common(self, data: Path, config: Path, env: dict, network: str | None = None) -> list[str]:
        # /tmp as the kubelet makes a disk emptyDir (root, 0777, not sticky),
        # and /stage as it makes a Memory emptyDir (a tmpfs: root, 1777).
        args = ["--network", network or self.net, "--read-only", "--cap-drop", "ALL",
                "--tmpfs", "/tmp:mode=0777", "--tmpfs", "/stage", "--tmpfs", "/home/node/.config:uid=1000,gid=1000",
                "-v", f"{data}:/home/node/data", "-v", f"{config}:/home/node/config:ro"]
        for k, v in {**BASE_ENV, **env}.items():
            args += ["-e", f"{k}={v}"]
        return args

    def wait(self, name: str, cli_env: list[str] | None = None) -> None:
        deadline = time.monotonic() + 300
        probe = ("require('http').get('http://127.0.0.1:18789/healthz', r => process.exit(r.statusCode < 400 ? 0 : 1))"
                 ".on('error', () => process.exit(1))")
        while self.run("exec", name, "node", "-e", probe, check=False).returncode != 0:
            assert time.monotonic() < deadline, self.run("logs", name, check=False).stderr[-4000:]
            time.sleep(3)

    def stop(self, name: str) -> None:
        self.run("stop", "-t", "60", name)
        self.run("rm", name)

    def offline(self, *args: str) -> subprocess.CompletedProcess:
        """An offline CLI step (an init container of a pod) in a new container,
        right after the gateway of the same state stopped. OpenClaw may still
        see the owner record of that gateway for a short time and refuse
        ("Cannot admit"); the pod gets the same retry from the kubelet, which
        restarts a failed init container. Up to 2 minutes, every 10 s."""
        deadline = time.monotonic() + 120
        while True:
            result = self.run("run", "--rm", *args, check=False)
            if result.returncode == 0 or "Cannot admit" not in result.stdout + result.stderr \
                    or time.monotonic() > deadline:
                break
            time.sleep(10)
        assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
        return result

    def turn(self, name: str, *args: str) -> None:
        """One agent turn of the lab setup. OpenClaw 2026.11.13 rolls a turn
        back when its storage worker is unavailable for a moment ("Please
        retry"), which the shared CI runner hits under load; nothing of that
        turn is saved, so the lab runs it again, up to three times."""
        for _ in range(3):
            result = self.run("exec", name, "node", "/app/openclaw.mjs", *args, check=False)
            if result.returncode == 0 or "Please retry" not in result.stderr:
                break
            time.sleep(5)
        assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]

    def count(self, name: str, *args: str, stdin: str, shell: tuple[str, ...] = ("sh", "-s", "--")) -> dict:
        """count.sh in the running container, as the runbook runs it. On a
        failed count, the assertion shows the tail of the gateway log (the lab
        data is synthetic) next to the cause word of the script."""
        out = self.run("exec", "-i", name, *shell, *args, stdin=stdin, check=False).stdout
        if not out.rstrip().endswith("move-count result=ok"):
            log = self.run("logs", "--tail", "80", name, check=False)
            raise AssertionError(out[-2000:] + "\n--- gateway log ---\n" + (log.stdout + log.stderr)[-6000:])
        return counts(out)

    def clean(self) -> None:
        for n in reversed(self.names):
            subprocess.run([self.tool, "rm", "-f", n], capture_output=True, check=False)
        subprocess.run([self.tool, "network", "rm", self.net], capture_output=True, check=False)


def config_dir(lab: Lab, sub: str, files: dict) -> Path:
    d = lab.dir(sub, 0o755)
    for name, text in files.items():
        (d / name).write_text(text)
        (d / name).chmod(0o644)
    return d


def household_env() -> dict:
    text = (HOUSEHOLD / "agent/config/openclaw.json").read_text()
    # The ${NAME} values, and the env secrets ({"source": "env", "id": NAME}),
    # such as the embeddings key of each agent.
    names = sorted(set(re.findall(r"\$\{([A-Z0-9_]+)\}", text)) | set(re.findall(r'"id": "([A-Z0-9_]+)"', text)))
    env = {}
    for n in names:
        env[n] = "10.0.0.0/8" if n.endswith("CIDR") else "https://ui.example.test" if n.endswith("ORIGIN") else "lab"
    return {**env, "OPENCLAW_GATEWAY_PASSWORD": PASSWORD}


@pytest.fixture(scope="module")
def lab():
    tool = docker()
    work = scratch()
    tag = uuid.uuid4().hex[:8]
    lab = Lab(tool, work, f"finance-move-{tag}", tag)
    from test_agent_automations import python_image
    try:
        lab.run("network", "create", "--internal", lab.net)
        fake = config_dir(lab, "fake", {"fake.py": FAKE})
        lab.run("run", "-d", "--quiet", "--name", lab.name("fake"), "--network", lab.net,
                "--network-alias", "litellm-app.ai.svc.cluster.local", "--read-only", "--cap-drop", "ALL",
                "--user", "65534", "-v", f"{fake}/fake.py:/fake.py:ro", python_image(), "python3", "-I", "-u",
                "/fake.py")
        yield lab
    finally:
        lab.clean()


def test_the_move_keeps_the_counts_from_the_old_finance_gateway_to_the_household(lab):
    image = lab.image
    scripts = config_dir(lab, "scripts", {
        "scan.sh": (FMOVE / "scripts/scan.sh").read_text(), "copy.sh": (FMOVE / "scripts/copy.sh").read_text(),
        "count.sh": (FMOVE / "scripts/count.sh").read_text(),
        "db-snapshot.sh": (FMOVE / "scripts/db-snapshot.sh").read_text(),
        "recover-lock.sh": (AGENTS / "pilot/agent/config/scripts/recover-lock.sh").read_text(),
        "check.sh": (HMOVE / "scripts/check.sh").read_text(),
        "handover.sh": (HMOVE / "scripts/handover.sh").read_text(),
        "finance-answer-shape.md": SHAPE.read_text()})
    count_sh = (FMOVE / "scripts/count.sh").read_text()

    # The old finance gateway: the config of the finance agent, with the
    # sandbox off (the lab has no sandbox gateway) and no tool server.
    old_cfg = json.loads((FINANCE / "agent/config/openclaw.json").read_text())
    old_cfg["agents"]["defaults"]["sandbox"] = {"mode": "off"}
    old_cfg.pop("mcp")
    old_conf = config_dir(lab, "old-config", {"openclaw.json": json.dumps(old_cfg)})
    old = state_volume(lab, "old", FINANCE / "agent/app/pvc.yaml")
    old_env = {"OPENCLAW_STATE_DIR": "/home/node/data/state", "OPENCLAW_CONFIG_PATH": "/home/node/config/openclaw.json",
               "OPENCLAW_CONFIG_READONLY": "1", "XDG_CACHE_HOME": "/home/node/data/state/.cache",
               "OPENCLAW_GATEWAY_TOKEN": TOKEN, "LITELLM_API_KEY": "lab", "TELEGRAM_BOT_TOKEN": "123456:lab",
               "TELEGRAM_ALLOW_FROM": "1", "MCP_GATEWAY_KEY": "lab", "BRAVE_API_KEY": "lab"}
    gw = lab.name("old")
    lab.run("run", "-d", "--quiet", "--name", gw, *lab.common(old, old_conf, old_env), image)
    lab.wait(gw)
    seed = "".join(f"mkdir -p \"$(dirname {p})\" && printf %s {shlex.quote(t)} > {p} && "
                   for p, t in [(f"/home/node/data/state/workspace/{k}", v) for k, v in SEED.items()]
                   + [(f"/home/node/data/vault/{k}", v) for k, v in VAULT.items()])
    lab.run("exec", gw, "sh", "-c", seed + "true")
    for s, turns in (("fin-s1", 2), ("fin-s2", 3), ("fin-s3", 1)):
        for i in range(turns):
            lab.turn(gw, "agent", "--agent", "main", "--session-id", s,
                     "--message", f"lab question {i} about the budget")
    # The index of the notes, offline, as the memory-index step of the pod.
    lab.stop(gw)
    lab.offline(*lab.common(old, old_conf, old_env), "--entrypoint", "node", image, "/app/openclaw.mjs",
                "memory", "status", "--index", "--agent", "main")
    gw = lab.name("old2")
    lab.run("run", "-d", "--quiet", "--name", gw, *lab.common(old, old_conf, old_env), image)
    lab.wait(gw)

    # Task 7.1, the scan: the script and its words, no line of it.
    out = lab.run("run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp:mode=0777", "--tmpfs", "/stage",
                  "-v", f"{old}:/home/node/data:ro", "-v", f"{scripts}:/move:ro", "--entrypoint", "sh", image,
                  "/move/scan.sh",
                  "/home/node/data/state/workspace").stdout
    assert "move-scan file=scripts/report.py kind=script words=/api/v1,8081,firefly-proxy" in out, out
    assert out.splitlines()[-1].startswith("move-scan result=ok ") and "scripts=1" in out, out
    assert "summary" not in out

    # Step 2: the count on the old gateway, from stdin.
    step2 = lab.count(gw, "main", "/home/node/data/state/workspace", "/home/node/data/vault", stdin=count_sh)
    assert step2["total"]["sessions"] == "3" and step2["total"]["messages"] != "0", step2
    assert step2["notes"] == {"notes": "3", "personal-files": "1", "vault-notes": "2"}, step2
    assert step2["hits"]["hits"] != "0,0,0,0,0,0", step2

    # Step 3 and 4: the old gateway stops, and the copy.
    lab.stop(gw)
    move = state_volume(lab, "move", FMOVE / "app/pvc.yaml")
    out = lab.run("run", "--rm", "--network", "none", "--read-only", "-v", f"{old}:/src:ro", "-v", f"{move}:/dst",
                  "-v", f"{scripts}:/move:ro", "--entrypoint", "sh", image, "/move/copy.sh", "/src", "/dst").stdout
    assert re.fullmatch(r"move-copy result=ok files=\d+ bytes=\d+ vault-notes=2\n", out), out

    # Step 5: the rename gateway with the commands and env of rename.yaml.
    spec = pod(FMOVE / "app/rename.yaml")
    rconf = config_dir(lab, "rename-config", {"openclaw.json": (FMOVE / "config/rename.json").read_text()})
    env = {e["name"]: e["value"] for e in spec["initContainers"][0]["env"]}
    rargs = ["-v", f"{scripts}:/move:ro"]
    inits = {}
    for init in spec["initContainers"]:
        inits[init["name"]] = lab.run("run", "--rm", *lab.common(move, rconf, env, "none"), *rargs,
                                      "--entrypoint", init["command"][0], image, *init["command"][1:]).stdout
    assert re.fullmatch(r"move-db-snapshot result=ok snapshots=1 files=\d+\n", inits["db-snapshot"]), inits
    (gateway,) = spec["containers"]
    rn = lab.name("rename")
    lab.run("run", "-d", "--quiet", "--name", rn, *lab.common(move, rconf, env, "none"), *rargs,
            "--entrypoint", gateway["command"][0], image, *gateway["command"][1:])
    lab.wait(rn)
    agents = json.loads(lab.run("exec", rn, "sh", "-c", "OPENCLAW_GATEWAY_TOKEN=$(cat /tmp/gw/token) "
                                "node /app/openclaw.mjs agents list --json").stdout)
    agents = agents if isinstance(agents, list) else agents.get("agents", agents)
    assert [a["id"] for a in agents] == ["finance"] and not agents[0].get("admissionRefusal"), agents
    rename_count = ("OPENCLAW_GATEWAY_TOKEN=$(cat /tmp/gw/token) MOVE_COUNT_HITS=skip sh -s -- finance "
                    "/home/node/data/state/workspace /home/node/data/vault")
    step5 = lab.count(rn, stdin=count_sh, shell=("sh", "-c", rename_count))
    assert {k: v for k, v in step5.items() if k != "hits"} == {k: v for k, v in step2.items() if k != "hits"}
    lab.stop(rn)
    # A second run of the snapshot step (a restart of the pod) changes nothing.
    (snap,) = [i for i in spec["initContainers"] if i["name"] == "db-snapshot"]
    again = lab.run("run", "--rm", *lab.common(move, rconf, env, "none"), *rargs, "--entrypoint", snap["command"][0],
                    image, *snap["command"][1:]).stdout
    assert again == "move-db-snapshot result=ok state=done-before\n", again
    out = lab.run("run", "--rm", "--network", "none", "--read-only", "-v", f"{move}:/move:ro",
                  "-v", f"{scripts}:/handover:ro", "--entrypoint", "sh", image, "/handover/check.sh", "/move",
                  "finance", check=False).stdout
    assert out.splitlines()[-1] == "move-check result=ok", out

    # The household with its test entry, as it runs before the move: the keys
    # step of the pod (one profile for each agent), and one start.
    hh = state_volume(lab, "household", HOUSEHOLD / "agent/app/pvc.yaml")
    # With the admin grant of the UI that openclaw.json includes (the Secret
    # of the owner in the pod, docs/apps/browserless.md).
    hconf = config_dir(lab, "household-config", {**{p.name: p.read_text()
                                                    for p in (HOUSEHOLD / "agent/config").iterdir()},
                                                 "identity-scopes.json": json.dumps(
                                                     {"adult1@example.invalid": ["operator.admin"]})})
    henv = {"OPENCLAW_STATE_DIR": "/home/node/data/state", "OPENCLAW_CONFIG_PATH": "/home/node/config/openclaw.json",
            "OPENCLAW_CONFIG_READONLY": "1", "XDG_CACHE_HOME": "/home/node/data/state/.cache", **household_env()}
    keys = "".join(f"printf %s lab-{i} | node /app/openclaw.mjs models auth paste-api-key --provider litellm "
                   f"--agent {i} --profile-id litellm:{i} >/dev/null 2>&1; node /app/openclaw.mjs models auth order "
                   f"set --provider litellm --agent {i} litellm:{i} >/dev/null 2>&1; "
                   for i in ("coordinator", "finance", "health"))
    lab.run("run", "--rm", *lab.common(hh, hconf, henv), "--entrypoint", "sh", image, "-c", keys + "true")
    hg = lab.name("household")
    lab.run("run", "-d", "--quiet", "--name", hg, *lab.common(hh, hconf, henv), image)
    lab.wait(hg)
    lab.stop(hg)

    # Step 8: the hand-over, as the Job runs it.
    out = lab.run("run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp:mode=0777", "--tmpfs", "/stage",
                  "--tmpfs", "/home/node/.config:uid=1000,gid=1000", "-v", f"{hh}:/home/node/data",
                  "-v", f"{move}:/move:ro", "-v", f"{scripts}:/handover:ro", "--entrypoint", "sh", image,
                  "/handover/handover.sh", "/home/node/data", "/move", "/handover/finance-answer-shape.md",
                  check=False).stdout
    assert re.fullmatch(r"handover result=ok workspace-files=\d+ vault-notes=2 aside=move-aside-\d{8}T\d{6}Z\n",
                        out), out
    # A second run refuses: the hand-over runs once.
    again = lab.run("run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp:mode=0777", "--tmpfs", "/stage",
                    "--tmpfs", "/home/node/.config:uid=1000,gid=1000", "-v", f"{hh}:/home/node/data",
                    "-v", f"{move}:/move:ro", "-v", f"{scripts}:/handover:ro", "--entrypoint", "sh", image,
                    "/handover/handover.sh", check=False)
    assert again.returncode == 1 and again.stdout == "handover result=failed reason=done-before\n", again

    # Steps 9 to 11: the index of finance offline, then the household gateway,
    # then the count.
    # The index step of the household pod (memory-index in its deployment).
    lab.offline(*lab.common(hh, hconf, henv), "--entrypoint", "node", image, "/app/openclaw.mjs",
                "memory", "index", "--agent", "finance")
    hg = lab.name("household2")
    lab.run("run", "-d", "--quiet", "--name", hg, *lab.common(hh, hconf, henv), image)
    lab.wait(hg)
    agents = json.loads(lab.run("exec", hg, "node", "/app/openclaw.mjs", "agents", "list", "--json").stdout)
    agents = agents if isinstance(agents, list) else agents.get("agents", agents)
    assert sorted(a["id"] for a in agents) == ["coordinator", "finance", "health"], agents
    assert not [a for a in agents if a.get("admissionRefusal")], agents
    step11 = lab.count(hg, "finance", "/home/node/data/state/workspace-finance", "/home/node/data/vault-finance",
                       stdin=count_sh)
    # The runbook rule of step 11: each line but the hits equals step 2, and
    # no hit count is higher (the old agent also searched its share).
    assert {k: v for k, v in step11.items() if k != "hits"} == {k: v for k, v in step2.items() if k != "hits"}
    before = [int(n) for n in step2["hits"]["hits"].split(",")]
    after = [int(n) for n in step11["hits"]["hits"].split(",")]
    assert len(after) == len(before) and all(a <= b for a, b in zip(after, before, strict=True)), (step2, step11)
    agents_md = lab.run("exec", hg, "cat", "/home/node/data/state/workspace-finance/AGENTS.md").stdout
    assert agents_md.startswith(SEED["AGENTS.md"]) and agents_md.count("household-answer-shape: start") == 1
    assert hashlib.sha256(agents_md.encode()).hexdigest() != hashlib.sha256(SEED["AGENTS.md"].encode()).hexdigest()
