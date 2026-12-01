"""The scheduled jobs of the finance agent (docs/apps/agent-platform.md,
"Scheduled jobs"): automations.json of its config, and the
automations-sync container that makes the jobs of the product equal to it.

The container tests start the product of the agent image (deployment.yaml,
by digest) with the config of finance and test values, on an internal
network with a fake model gateway and a fake MCP server at the names of the
config. Then the sync script of the pod runs next to it, as the pod runs it,
with one change: a pass each second, not each hour. The tests change
the list between passes. They need Docker: without it a test is skipped,
except in CI, where it fails.
"""

import json
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from itertools import pairwise
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
FINANCE = AGENTS / "finance/agent"
SCRIPT = AGENTS / "pilot/agent/config/scripts/automations-sync.sh"
LIST = FINANCE / "config/automations.json"
PROBE = AGENTS / "finance/checks/app/mcp-gateway-probe.yaml"

ZONE = "Europe/Vienna"
CHAT = "111111111"
TOKEN = "test-gateway-token"
EVERY = 1


def agent_pod() -> dict:
    (doc,) = [d for d in yaml.safe_load_all((FINANCE / "app/deployment.yaml").read_text()) if d]
    return doc["spec"]["template"]["spec"]


def container(name: str) -> dict:
    (only,) = [c for c in agent_pod()["containers"] if c["name"] == name]
    return only


def init_container(name: str) -> dict:
    (only,) = [c for c in agent_pod()["initContainers"] if c["name"] == name]
    return only


IMAGE = container("agent")["image"]


def message(key: str) -> str:
    file = f"automations/{key}.md"
    return (f"This is the scheduled job {key}. Read the file {file} in your workspace and "
            f"do the task it describes. If that file is missing or empty, reply with one line: "
            f"the task file {file} is missing.")


# The files in git


def test_each_job_of_the_list_is_neutral_and_names_its_task_file():
    jobs = json.loads(LIST.read_text())["jobs"]
    keys = [j["key"] for j in jobs]
    assert len(keys) == len(set(keys))
    for job in jobs:
        assert set(job) == {"key", "cron", "message", "enabled"}
        assert re.fullmatch(r"[a-z0-9-]+", job["key"])
        assert len(job["cron"].split()) == 5
        # The same text for each job, with its key: the task is in the
        # workspace, never in git.
        assert job["message"] == message(job["key"])


def test_the_two_jobs_of_the_host_are_in_the_list_and_on_since_the_task_files_are_written():
    jobs = {j["key"]: (j["cron"], j["enabled"]) for j in json.loads(LIST.read_text())["jobs"]}
    assert jobs == {"weekday-check": ("0 9 * * 1-5", True), "weekly-review": ("0 18 * * 0", True)}


def test_each_job_of_an_agent_with_its_own_bot_names_that_account():
    """In a gateway of more than one Telegram account, a job with no
    "accountId" sends its result with the account of the last turn of the
    main session of its agent, then of its binding, then the default account
    of the gateway (resolveDeliveryTarget, OpenClaw 2026.11.13). A moved
    session can hold an account that is not there, and the default account
    is the bot of another agent. So each job of an agent with its own bot
    names that bot, and an account named is an account of the gateway."""
    lists = sorted(AGENTS.glob("*/agent/config/automations.json"))
    assert lists
    for path in lists:
        config = json.loads((path.parent / "openclaw.json").read_text())
        accounts = config.get("channels", {}).get("telegram", {}).get("accounts", {})
        bound = {b["agentId"]: b["match"]["accountId"] for b in config.get("bindings", [])
                 if b.get("match", {}).get("channel") == "telegram" and b["match"].get("accountId")}
        for job in json.loads(path.read_text())["jobs"]:
            agent = job.get("agentId", "main")
            if len(accounts) > 1 and agent in bound:
                assert job.get("accountId") == bound[agent], (path, job["key"])
            if "accountId" in job:
                assert job["accountId"] in accounts, (path, job["key"])


def declared(tmp_path, jobs) -> list[list[str]]:
    """The lines of declared() of the script for a list of jobs."""
    if not shutil.which("node"):
        pytest.skip("no node")
    (function,) = re.findall(r"(?ms)^declared\(\) \{.*?^\}$", SCRIPT.read_text())
    (tmp_path / "list.json").write_text(json.dumps({"jobs": jobs}))
    program = f"LIST={tmp_path / 'list.json'}\n{function}\ndeclared"
    out = subprocess.run(["sh", "-c", program], capture_output=True, text=True, timeout=30,
                         check=False)
    return [line.split(" ") for line in out.stdout.splitlines()] if out.returncode == 0 else []


def test_the_account_of_a_job_goes_to_its_add(tmp_path):
    job = {"key": "a", "cron": "0 9 * * *", "message": "m", "enabled": True, "agentId": "finance"}
    lines = declared(tmp_path, [job, {**job, "key": "b", "accountId": "finance"}])
    assert [line[4:] for line in lines] == [["finance", "-"], ["finance", "finance"]]
    # A bad account is a bad entry: the pass changes nothing.
    assert declared(tmp_path, [{**job, "accountId": "Finance Bot"}]) == []
    text = SCRIPT.read_text()
    assert '    account=${rest#*,}\n' in text
    assert '    if [ "$account" != - ]; then set -- "$@" --account "$account"; fi\n' in text


def test_the_config_maps_hold_the_list_and_the_script():
    # In the Kustomization of the pod, with a hash in each name: a change of
    # the list starts the pod again (test_agent_rollout.py).
    kustomization = yaml.safe_load((FINANCE / "app/kustomization.yaml").read_text())
    files = {m["name"]: m["files"] for m in kustomization["configMapGenerator"]}
    assert "automations.json=../config/automations.json" in files["agent-config"]
    assert ("automations-sync.sh=../../../pilot/agent/config/scripts/automations-sync.sh"
            in files["agent-scripts"])


def test_the_sync_container_gets_two_values_of_the_secret_and_the_zone_of_the_cluster():
    sync = container("automations-sync")
    assert sync["command"] == ["sh", "/scripts/automations-sync.sh"]
    assert "envFrom" not in sync
    env = {e["name"]: e for e in sync["env"]}
    secret = {n for n, e in env.items() if "valueFrom" in e}
    assert secret == {"OPENCLAW_GATEWAY_TOKEN", "TELEGRAM_ALLOW_FROM"}
    for name in secret:
        assert env[name]["valueFrom"]["secretKeyRef"] == {"name": "agent-secret", "key": name}
    assert env["TZ"]["value"] == "${TIMEZONE}"
    assert env["OPENCLAW_CONFIG_PATH"]["value"] == "/home/node/config/openclaw.json"
    # The config and the scripts, read only: no state, and not the client
    # certificate of the sandbox gateway (user-config).
    mounts = {m["name"]: m for m in sync["volumeMounts"]}
    assert set(mounts) == {"config", "scripts", "tmp"}
    assert mounts["config"]["readOnly"] and mounts["scripts"]["readOnly"]


# The lab

FAKE = r'''
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

# The turn of each request: the name of the first text of MARKERS that the
# messages hold, or "other" (a turn of the product that no test starts,
# such as its heartbeat).
MARKERS = json.loads(os.environ.get("MARKERS", "{}"))


def log(line):
    print(line, flush=True)


def turn(body):
    text = json.dumps(body.get("messages", []))
    return next((name for name, marker in MARKERS.items() if marker in text), "other")


def events(model, block, delta, stop):
    yield "message_start", {"type": "message_start", "message": {
        "id": "msg_test", "type": "message", "role": "assistant", "model": model,
        "content": [], "stop_reason": None, "usage": {"input_tokens": 1, "output_tokens": 0}}}
    yield "content_block_start", {"type": "content_block_start", "index": 0, "content_block": block}
    yield "content_block_delta", {"type": "content_block_delta", "index": 0, "delta": delta}
    yield "content_block_stop", {"type": "content_block_stop", "index": 0}
    yield "message_delta", {"type": "message_delta", "delta": {"stop_reason": stop},
                            "usage": {"output_tokens": 1}}
    yield "message_stop", {"type": "message_stop"}


class Model(BaseHTTPRequestHandler):
    """The model: it asks for a search of the finance tools, then answers.
    Each line names the turn of the request (MARKERS)."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if not self.path.endswith("/messages"):
            self.send_response(404)
            self.end_headers()
            return
        tools = sorted(t.get("name", "") for t in body.get("tools", []))
        results = [c for m in body.get("messages", []) if isinstance(m.get("content"), list)
                   for c in m["content"] if c.get("type") == "tool_result"]
        if results:
            text = json.dumps(results[-1].get("content"))
            found = sorted(set(__import__("re").findall(r"firefly__[a-z_]+", text)))
            log(f"search {turn(body)} " + json.dumps(found))
            it = events(body.get("model"), {"type": "text", "text": ""},
                        {"type": "text_delta", "text": "test reply"}, "end_turn")
        else:
            log(f"tools {turn(body)} " + json.dumps(tools))
            it = events(body.get("model"),
                        {"type": "tool_use", "id": "toolu_test", "name": "tool_search", "input": {}},
                        {"type": "input_json_delta", "partial_json": json.dumps({"query": "firefly"})},
                        "tool_use")
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for name, data in it:
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()


TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object", "properties": {}}}
         for n in ("get_summary", "create_transaction", "delete_transaction")]


class Mcp(BaseHTTPRequestHandler):
    """The MCP gateway: three tools, one of them a delete."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(405)
        self.end_headers()

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if "id" not in req:
            self.send_response(202)
            self.end_headers()
            return
        method = req.get("method")
        if method == "initialize":
            result = {"protocolVersion": req["params"].get("protocolVersion", "2025-06-18"),
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "test", "version": "0"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        else:
            result = {}
        out = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 3000), Mcp).serve_forever, daemon=True).start()
ThreadingHTTPServer(("0.0.0.0", 4000), Model).serve_forever()
'''


def python_image() -> str:
    (doc,) = [d for d in yaml.safe_load_all(PROBE.read_text()) if d and d["kind"] == "CronJob"]
    return doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["image"]


def run(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(args, capture_output=True, text=True, timeout=600, check=False)
    if check:
        assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
    return result


# A gateway of OpenClaw 2026.11.12 publishes the model runtime of its agents
# after it is ready, and an add in that window is refused before it stores
# anything: "invalid cron.add params: prepared model runtime publication was
# superseded". The seed adds of the labs try that error again as the sync
# script does (add_job in automations-sync.sh): five tries in all, after 2,
# 4, 8 and 16 seconds. Any other error fails at once.
PUBLICATION_SUPERSEDED = "prepared model runtime publication was superseded"


def add_retrying(args: list[str], pause=time.sleep) -> subprocess.CompletedProcess:
    """Run an `automations add` command (args, from docker exec on) as run()
    does, with the retry of the add of the sync script."""
    for tries in range(1, 6):
        result = run(args, check=False)
        if result.returncode == 0:
            return result
        if tries == 5 or PUBLICATION_SUPERSEDED not in result.stdout + result.stderr:
            break
        pause(2 ** tries)
    raise AssertionError((result.stdout + result.stderr)[-4000:])


# The two turns of test_a_scheduled_turn_gets_the_tools_of_a_chat_turn_and_
# the_same_finance_tools, by a text of their first message.
CHAT_TURN = "a chat turn"
MARKERS = {"chat": CHAT_TURN, "job": "This is the scheduled job weekday-check."}

# The list of the lab: one job on and one off.
JOBS = [{"key": "weekday-check", "cron": "0 9 * * 1-5", "message": message("weekday-check"), "enabled": True},
        {"key": "weekly-review", "cron": "0 18 * * 0", "message": message("weekly-review"), "enabled": False}]


class Lab:
    def __init__(self, tool: str, work: Path, names: dict):
        self.tool, self.work, self.names = tool, work, names

    def cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return run([self.tool, "exec", self.names["gateway"], "node", "/app/openclaw.mjs", *args],
                   check=check)

    def add(self, *args: str) -> subprocess.CompletedProcess:
        return add_retrying([self.tool, "exec", self.names["gateway"], "node", "/app/openclaw.mjs",
                             "automations", "add", *args])

    def jobs(self) -> dict:
        out = json.loads(self.cli("automations", "list", "--all", "--json").stdout)
        assert not out["hasMore"]
        return {j.get("declarationKey") or j["name"]: j for j in out["jobs"]}

    def log(self) -> list[str]:
        result = run([self.tool, "logs", self.names["sync"]])
        return (result.stdout + result.stderr).splitlines()

    def passes(self) -> list[str]:
        return [line for line in self.log() if line.startswith("automations-sync result=")]

    def write_list(self, text: str) -> None:
        path = self.work / "config/automations.json"
        path.write_text(text)
        path.chmod(0o644)

    def next_pass(self, limit: float = 120) -> list[str]:
        """The lines of the second pass that starts after now (the first may
        have read the list before the change)."""
        count = len(self.passes())
        deadline = time.monotonic() + limit
        while len(self.passes()) < count + 2:
            assert time.monotonic() < deadline, self.log()
            time.sleep(1)
        lines = self.log()
        ends = [i for i, line in enumerate(lines) if line.startswith("automations-sync result=")]
        start = ends[count] + 1
        return lines[start:ends[count + 1] + 1]


@pytest.fixture(scope="module")
def lab():
    tool = docker()
    work = scratch()
    for sub in ("config", "scripts", "fake", "nolist"):
        (work / sub).mkdir()
        (work / sub).chmod(0o755)
    for config in ("config", "nolist"):
        shutil.copy(FINANCE / "config/openclaw.json", work / config / "openclaw.json")
        shutil.copy(FINANCE / "config/sandbox-policy.yaml", work / config / "sandbox-policy.yaml")
    (work / "config/automations.json").write_text(json.dumps({"jobs": JOBS}))
    text = SCRIPT.read_text()
    assert text.count("\nEVERY=3600\n") == 1
    (work / "scripts/automations-sync.sh").write_text(text.replace("\nEVERY=3600\n", f"\nEVERY={EVERY}\n"))
    (work / "fake/fake.py").write_text(FAKE)
    for path in work.rglob("*"):
        if path.is_file():
            path.chmod(0o644)
    # The state volume: its root has the mode of the claim (1777, the sticky
    # bit of kube-system/local-path-provisioner).
    (work / "data").mkdir()
    (work / "data").chmod(0o1777)
    tag = uuid.uuid4().hex[:8]
    net = f"automations-{tag}"
    names = {n: f"automations-{n}-{tag}" for n in ("fake", "gateway", "sync", "nolist")}
    env = ["-e", "OPENCLAW_CONFIG_PATH=/home/node/config/openclaw.json", "-e", "OPENCLAW_CONFIG_READONLY=1",
           "-e", "OPENCLAW_NO_AUTO_UPDATE=1", "-e", "DO_NOT_TRACK=1", "-e", "OPENCLAW_OFFLINE=1",
           "-e", f"OPENCLAW_GATEWAY_TOKEN={TOKEN}", "-e", f"TELEGRAM_ALLOW_FROM={CHAT}"]
    base = ["--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp:uid=1000,gid=1000"]
    try:
        run([tool, "network", "create", "--internal", net])
        run([tool, "run", "-d", "--quiet", "--name", names["fake"], "--network", net,
             "--network-alias", "litellm-app.ai.svc.cluster.local",
             "--network-alias", "mcp-gateway.ai.svc.cluster.local",
             "--read-only", "--cap-drop", "ALL", "--user", "65534", "-e", f"MARKERS={json.dumps(MARKERS)}",
             "-v", f"{work}/fake/fake.py:/fake.py:ro", python_image(), "python3", "-I", "-u", "/fake.py"])
        # The doctor step of the pod, with its command and env: it makes the
        # job of the heartbeat ("Proactive check (main)").
        doctor = init_container("doctor")
        run([tool, "run", "--rm", "--network", net, *base,
             *[a for e in doctor["env"] for a in ("-e", f"{e['name']}={e['value']}")],
             "-e", f"OPENCLAW_GATEWAY_TOKEN={TOKEN}", "-e", f"TELEGRAM_ALLOW_FROM={CHAT}",
             "-e", "LITELLM_API_KEY=test", "-e", "TELEGRAM_BOT_TOKEN=123456:test",
             "-e", "MCP_GATEWAY_KEY=test", "-e", "BRAVE_API_KEY=test",
             "--tmpfs", "/home/node/.config:uid=1000,gid=1000",
             "-v", f"{work}/config:/home/node/config:ro", "-v", f"{work}/data:/home/node/data",
             "--entrypoint", doctor["command"][0], IMAGE, *doctor["command"][1:]])
        # The gateway as in the pod: no TZ, so it runs in UTC.
        run([tool, "run", "-d", "--quiet", "--name", names["gateway"], "--network", net, *base, *env,
             "--tmpfs", "/home/node/.config:uid=1000,gid=1000",
             "-v", f"{work}/config:/home/node/config:ro",
             "-v", f"{work}/data:/home/node/data",
             "-e", "OPENCLAW_STATE_DIR=/home/node/data/state",
             "-e", "XDG_CACHE_HOME=/home/node/data/state/.cache",
             "-e", "LITELLM_API_KEY=test", "-e", "TELEGRAM_BOT_TOKEN=123456:test",
             "-e", "MCP_GATEWAY_KEY=test", "-e", "BRAVE_API_KEY=test", IMAGE])
        lab = Lab(tool, work, names)
        deadline = time.monotonic() + 300
        while lab.cli("automations", "status", check=False).returncode != 0:
            assert time.monotonic() < deadline, run([tool, "logs", names["gateway"]]).stderr[-4000:]
            time.sleep(3)
        # Before the sync: a job made in a chat (no key), and a job of the
        # list that git dropped since.
        lab.add("--agent", "main", "--name", "made-in-a-chat", "--cron", "0 7 * * *",
                "--session", "isolated", "--message", "a task of a chat", "--no-deliver")
        lab.add("--agent", "main", "--declaration-key", "flux:dropped", "--name", "dropped",
                "--cron", "0 8 * * *", "--session", "isolated", "--message", "an old task", "--no-deliver")
        # The sync container as in the pod: its env, the config and the
        # scripts, /tmp, and nothing else writable (no user-config).
        sync = container("automations-sync")
        run([tool, "run", "-d", "--quiet", "--name", names["sync"], "--network", f"container:{names['gateway']}",
             *base, *env, "-e", f"TZ={ZONE}", "-v", f"{work}/config:/home/node/config:ro",
             "-v", f"{work}/scripts:/scripts:ro",
             "--entrypoint", sync["command"][0], IMAGE, *sync["command"][1:]])
        deadline = time.monotonic() + 120
        while not lab.passes():
            assert time.monotonic() < deadline, lab.log()
            time.sleep(1)
        lab.first = lab.log()
        yield lab
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def test_the_sync_makes_each_job_of_the_list(lab):
    jobs = lab.jobs()
    for job in JOBS:
        made = jobs["flux:" + job["key"]]
        assert made["enabled"] is job["enabled"]
        assert made["agentId"] == "main"
        assert made["description"] == f"git enabled={str(job['enabled']).lower()}"
        assert made["schedule"] == {"kind": "cron", "expr": job["cron"], "tz": ZONE}
        assert made["sessionTarget"] == "isolated"
        # Each run uses the tool policy of the agent as it is then: its
        # sandbox, its deny list and its MCP filter.
        assert made["payload"] == {"kind": "agentTurn", "message": job["message"], "toolsAllow": ["*"]}
        assert made["delivery"] == {"mode": "announce", "channel": "telegram", "to": CHAT}
    assert "automations-sync key=weekday-check result=ok state=on" in lab.first
    assert "automations-sync key=weekly-review result=ok state=off" in lab.first
    assert "automations-sync result=ok jobs=2" in lab.first
    # No homes.json in the config of finance: no session check
    # (test_session_check.py has the household).
    assert not [line for line in lab.first if line.startswith("session-check")]


def test_the_time_of_a_job_is_in_its_zone_not_in_the_zone_of_the_gateway(lab):
    job = lab.jobs()["flux:weekday-check"]
    run_at = time.gmtime(job["state"]["nextRunAtMs"] / 1000)
    # 09:00 in Vienna is 08:00 UTC in winter and 07:00 UTC in summer.
    assert (run_at.tm_hour, run_at.tm_min) in {(8, 0), (7, 0)}


def test_the_sync_removes_a_dropped_job_and_keeps_each_job_it_does_not_own(lab):
    jobs = lab.jobs()
    assert "flux:dropped" not in jobs
    assert "made-in-a-chat" in jobs
    assert "Proactive check (main)" in jobs  # the heartbeat, made by doctor
    assert "automations-sync key=dropped result=removed" in lab.first


def test_a_change_made_in_a_chat_goes_back_to_git(lab):
    job = lab.jobs()["flux:weekday-check"]
    lab.cli("automations", "edit", job["id"], "--message", "a change of a chat", "--cron", "0 10 * * *")
    lab.next_pass()
    again = lab.jobs()["flux:weekday-check"]
    assert again["id"] == job["id"]
    assert again["schedule"] == job["schedule"]
    assert again["payload"] == job["payload"]


def test_git_decides_on_and_off_in_one_way(lab):
    """false: off at each pass. true: on when the job is made or git changes
    to true; a stop in a chat holds until then."""
    jobs = lab.jobs()
    on, off = jobs["flux:weekday-check"], jobs["flux:weekly-review"]
    # A stop in a chat of a job that git has on: it stays off.
    lab.cli("automations", "disable", on["id"])
    # A start in a chat of a job that git has off: git turns it off again.
    lab.cli("automations", "enable", off["id"])
    lines = lab.next_pass()
    assert "automations-sync key=weekday-check result=ok state=stopped" in lines
    assert "automations-sync key=weekly-review result=ok state=off" in lines
    jobs = lab.jobs()
    assert not jobs["flux:weekday-check"]["enabled"]
    assert not jobs["flux:weekly-review"]["enabled"]
    # The next pass does not change that.
    lines = lab.next_pass()
    assert "automations-sync key=weekday-check result=ok state=stopped" in lines
    assert not lab.jobs()["flux:weekday-check"]["enabled"]
    # git turns weekly-review on, and weekday-check off: each follows.
    swapped = [{**JOBS[0], "enabled": False}, {**JOBS[1], "enabled": True}]
    lab.write_list(json.dumps({"jobs": swapped}))
    lines = lab.next_pass()
    assert "automations-sync key=weekday-check result=ok state=off" in lines
    assert "automations-sync key=weekly-review result=ok state=on" in lines
    jobs = lab.jobs()
    assert not jobs["flux:weekday-check"]["enabled"]
    assert jobs["flux:weekly-review"]["enabled"]
    assert jobs["flux:weekday-check"]["id"] == on["id"]
    # git turns weekday-check on again: it starts, the stop of the chat is over.
    lab.write_list(json.dumps({"jobs": JOBS}))
    lines = lab.next_pass()
    assert "automations-sync key=weekday-check result=ok state=on" in lines
    assert lab.jobs()["flux:weekday-check"]["enabled"]


def test_a_job_with_no_git_value_it_can_read_is_a_stop_of_the_owner(lab):
    """A chat can edit the description that holds the git value. A job that
    is off and has no value the sync can read stays off: one line says so,
    and the sync writes the value."""
    job = lab.jobs()["flux:weekday-check"]
    assert job["enabled"]
    start = len(lab.log())
    lab.cli("automations", "disable", job["id"])
    lab.cli("automations", "edit", job["id"], "--description", "a note of a chat")
    try:
        # The first pass that reads the job after the change says so once
        # and writes the value. That can be the pass after the one that runs
        # now, when that one read the jobs before the change: so wait for
        # the note first. A pass that starts after it says stopped.
        note = "automations-sync key=weekday-check result=ok state=stopped note=no-git-value"
        deadline = time.monotonic() + 120
        while note not in lab.log()[start:]:
            assert time.monotonic() < deadline, lab.log()
            time.sleep(1)
        lines = lab.next_pass()
        since = lab.log()[start:]
        assert since.count(note) == 1
        assert "automations-sync key=weekday-check result=ok state=stopped" in lines
        again = lab.jobs()["flux:weekday-check"]
        assert not again["enabled"]
        assert again["description"] == "git enabled=true"
    finally:
        lab.cli("automations", "enable", job["id"])


@pytest.mark.parametrize("missing", ["TZ", "TELEGRAM_ALLOW_FROM"])
def test_a_missing_zone_or_chat_fails_at_each_pass_and_changes_nothing(lab, missing):
    """The failed line comes again at each pass, so the alert holds until
    the fix (the lab runs a pass each EVERY seconds)."""
    before = {k: (j["id"], j["enabled"]) for k, j in lab.jobs().items()}
    sync = container("automations-sync")
    env = {"TZ": ZONE, "OPENCLAW_GATEWAY_TOKEN": TOKEN, "TELEGRAM_ALLOW_FROM": CHAT}
    del env[missing]
    result = run([lab.tool, "run", "--rm", "--name", lab.names["nolist"],
                  "--network", f"container:{lab.names['gateway']}", "--read-only", "--cap-drop", "ALL",
                  *[f"-e{k}={v}" for k, v in env.items()],
                  "-v", f"{lab.work}/config:/home/node/config:ro", "-v", f"{lab.work}/scripts:/scripts:ro",
                  "--entrypoint", "timeout", IMAGE, str(2 * EVERY + 2), *sync["command"]], check=False)
    reason = {"TZ": "no-zone", "TELEGRAM_ALLOW_FROM": "no-chat"}[missing]
    lines = result.stdout.splitlines()
    assert len(lines) >= 2, result
    assert set(lines) == {f"automations-sync result=failed reason={reason}"}
    assert {k: (j["id"], j["enabled"]) for k, j in lab.jobs().items()} == before


def test_a_scheduled_turn_gets_the_tools_of_a_chat_turn_and_the_same_finance_tools(lab):
    """One run of a declared job, then one chat turn of the agent. The fake
    model records the tools each is offered, and the finance tools that a
    search finds, with the turn of each request: a turn of the product that
    the test did not start (its heartbeat comes at a time of its own) is
    not one of the two. The delivery fails here (no Telegram), and the turn
    is ok."""
    assert MARKERS["job"] in message("weekday-check")
    job = lab.jobs()["flux:weekday-check"]
    result = json.loads(lab.cli("automations", "run", job["id"], "--wait", "--wait-timeout", "4m",
                                "--json", check=False).stdout)
    assert result["status"] == "ok", result
    assert result["run"]["delivery"]["resolved"] == {"ok": True, "channel": "telegram", "to": CHAT,
                                                     "source": "explicit"}
    lab.cli("agent", "--agent", "main", "--message", CHAT_TURN, "--json")
    lines = run([lab.tool, "logs", lab.names["fake"]]).stdout.splitlines()

    def seen(turn, kind):
        # One value for each turn: each request of the turn was offered the
        # same tools, and each search found the same.
        (only,) = {line.split(" ", 2)[2] for line in lines if line.startswith(f"{kind} {turn} ")}
        return set(json.loads(only))

    tools = seen("job", "tools")
    # The sandbox tools and the search of deferred tools, as in a chat.
    assert {"exec", "read", "tool_search", "dispatch_action"} <= tools
    assert tools <= seen("chat", "tools")
    # The MCP filter of the config holds in both: no delete.
    assert seen("job", "search") == seen("chat", "search") == {
        "firefly__get_summary", "firefly__create_transaction"}


@pytest.mark.parametrize("text", [
    "{not json",
    "",
    json.dumps({"jobs": "none"}),
    json.dumps({"jobs": [JOBS[0], {**JOBS[1], "enabled": "yes"}]}),
    json.dumps({"jobs": [JOBS[0], JOBS[0]]}),
])
def test_a_list_that_does_not_parse_changes_nothing(lab, text):
    before = {k: (j["id"], j["enabled"]) for k, j in lab.jobs().items()}
    lab.write_list(text)
    try:
        lines = lab.next_pass()
        assert lines == ["automations-sync result=failed reason=bad-list"]
        assert {k: (j["id"], j["enabled"]) for k, j in lab.jobs().items()} == before
    finally:
        lab.write_list(json.dumps({"jobs": JOBS}))
        lab.next_pass()


def test_a_missing_list_declares_nothing_and_changes_nothing(lab):
    before = {k: j["id"] for k, j in lab.jobs().items()}
    sync = container("automations-sync")
    result = run([lab.tool, "run", "--rm", "--name", lab.names["nolist"],
                  "--network", f"container:{lab.names['gateway']}", "--read-only", "--cap-drop", "ALL",
                  "-e", f"TZ={ZONE}", "-e", f"OPENCLAW_GATEWAY_TOKEN={TOKEN}", "-e", f"TELEGRAM_ALLOW_FROM={CHAT}",
                  "-v", f"{lab.work}/nolist:/home/node/config:ro", "-v", f"{lab.work}/scripts:/scripts:ro",
                  "--entrypoint", "timeout", IMAGE, "10", *sync["command"]], check=False)
    assert result.stdout.splitlines() == ["automations-sync result=none"]
    assert {k: j["id"] for k, j in lab.jobs().items()} == before


def test_an_empty_list_on_purpose_removes_each_job_of_git(lab):
    start = len(lab.log())
    lab.write_list(json.dumps({"jobs": []}))
    removed = [f"automations-sync key={key} result=removed" for key in ("weekday-check", "weekly-review")]
    try:
        # The first pass that reads the empty list removes the two jobs. It
        # can be the pass after the one that runs now, when that one read
        # the list before the change: so wait for the remove lines first.
        deadline = time.monotonic() + 120
        while not all(line in lab.log()[start:] for line in removed):
            assert time.monotonic() < deadline, lab.log()
            time.sleep(1)
        # A pass that starts after them finds nothing to do.
        assert lab.next_pass() == ["automations-sync result=ok jobs=0"]
        since = lab.log()[start:]
        for line in removed:
            assert since.count(line) == 1
        jobs = lab.jobs()
        assert not [k for k in jobs if k.startswith("flux:")]
        assert "made-in-a-chat" in jobs
    finally:
        lab.write_list(json.dumps({"jobs": JOBS}))
        lab.next_pass()


def test_the_log_holds_keys_and_results_only(lab):
    pattern = re.compile(
        r"automations-sync (key=[a-z0-9-]+ result=(ok state=(on|off|stopped( note=no-git-value)?)|failed|removed)"
        r"|result=(ok jobs=\d+|none|failed reason=[a-z-]+( jobs=\d+ failed=\d+)?))")
    lines = lab.log()
    assert lines
    for line in lines:
        assert pattern.fullmatch(line), line
        assert CHAT not in line and TOKEN not in line


# A failed pass comes again soon

FAKE_CLI = r"""#!/bin/sh
# `node` for the sync script: the CLI of the product is a fake whose first
# FAIL_ADDS adds fail (a gateway that has not done its startup inspection);
# each other use is the node of the image.
if [ "$1" != /app/openclaw.mjs ]; then exec /usr/local/bin/node "$@"; fi
case "$2 $3" in
  "automations status") exit 0 ;;
  "automations list") echo '{"jobs": [], "hasMore": false}' ;;
  "automations add")
    n=$(cat /tmp/adds 2>/dev/null || echo 0)
    echo $((n + 1)) > /tmp/adds
    [ "$n" -ge "$FAIL_ADDS" ] || exit 1
    echo '{"job": {"id": "job-1", "enabled": true}}' ;;
  *) exit 0 ;;
esac
"""


def test_a_failed_pass_comes_again_after_retry_then_twice_as_long():
    tool = docker()
    work = scratch()
    for sub in ("config", "scripts", "bin"):
        (work / sub).mkdir()
        (work / sub).chmod(0o755)
    (work / "config/automations.json").write_text(json.dumps({"jobs": JOBS[:1]}))
    text = SCRIPT.read_text()
    assert text.count("\nRETRY=60\n") == 1
    (work / "scripts/automations-sync.sh").write_text(text.replace("\nRETRY=60\n", "\nRETRY=1\n"))
    (work / "bin/node").write_text(FAKE_CLI)
    for path in work.rglob("*"):
        if path.is_file():
            path.chmod(0o755)
    name = f"automations-retry-{uuid.uuid4().hex[:8]}"
    try:
        run([tool, "run", "-d", "--quiet", "--name", name, "--network", "none", "--read-only",
             "--cap-drop", "ALL", "--tmpfs", "/tmp:uid=1000,gid=1000",
             "-e", "PATH=/fake:/usr/local/bin:/usr/bin:/bin", "-e", f"TZ={ZONE}",
             "-e", f"TELEGRAM_ALLOW_FROM={CHAT}", "-e", "FAIL_ADDS=3",
             "-v", f"{work}/config:/home/node/config:ro", "-v", f"{work}/scripts:/scripts:ro",
             "-v", f"{work}/bin:/fake:ro", "--entrypoint", "sh", IMAGE, "/scripts/automations-sync.sh"])
        deadline = time.monotonic() + 60
        while True:
            lines = run([tool, "logs", "-t", name]).stdout.splitlines()
            passes = [line.split(" ", 1) for line in lines if " automations-sync result=" in line]
            if len(passes) >= 4 or time.monotonic() > deadline:
                break
            time.sleep(1)
    finally:
        run([tool, "rm", "-f", name], check=False)
    assert [p[1] for p in passes[:4]] == ["automations-sync result=failed reason=job jobs=1 failed=1"] * 3 + [
        "automations-sync result=ok jobs=1"], lines
    stamps = [datetime.fromisoformat(p[0]).timestamp() for p in passes[:4]]
    gaps = [b - a for a, b in pairwise(stamps)]
    # RETRY (1 s), then 2 s, then 4 s, each plus the time of a pass.
    for gap, pause in zip(gaps, (1, 2, 4)):
        assert pause <= gap < pause + 5, gaps


# The retry of an add (add_job in the script), on a stand-in for the CLI: no
# Docker. The stand-in fails with the given errors, one per try, then prints
# the JSON of a job; sleep only counts its pauses.
SUPERSEDED = ("invalid cron.add params: prepared model runtime publication was superseded"
              " for /home/node/.openclaw/agents/finance/agent")


def add_with(tmp_path, errors):
    (function,) = re.findall(r"(?ms)^SUPERSEDED=.*?^add_job\(\) \{.*?^\}$", SCRIPT.read_text())
    function = function.replace("/tmp/automations-add.err", str(tmp_path / "add.err"))
    calls, pauses = tmp_path / "calls", tmp_path / "pauses"
    program = "\n".join([
        f"errors='{chr(10).join(errors)}'",
        "oc() {",
        f'  echo "$*" >> {calls}',
        f'  n=$(wc -l < {calls})',
        '  e=$(printf "%s\\n" "$errors" | sed -n "${n}p")',
        '  case "$e" in exit=*) return "${e#exit=}" ;; esac',
        '  if [ -n "$e" ]; then echo "$e" >&2; return 1; fi',
        "  echo '{\"job\": {\"id\": \"j1\", \"enabled\": true}}'",
        "}",
        f'sleep() {{ echo "$1" >> {pauses}; }}',
        function,
        'if add_job --agent finance --json; then echo "ok $made"; else echo "failed $add_reason"; fi',
    ])
    out = subprocess.run(["sh", "-c", program], capture_output=True, text=True, timeout=30, check=True).stdout
    count = len(calls.read_text().splitlines())
    waits = pauses.read_text().split() if pauses.exists() else []
    return out.strip(), count, waits


def test_an_add_tries_again_while_the_publication_is_superseded(tmp_path):
    out, count, waits = add_with(tmp_path, [SUPERSEDED, SUPERSEDED])
    assert out == 'ok {"job": {"id": "j1", "enabled": true}}'
    assert (count, waits) == (3, ["2", "4"])


def test_an_add_stops_after_five_tries(tmp_path):
    out, count, waits = add_with(tmp_path, [SUPERSEDED] * 6)
    assert (out, count, waits) == ("failed add-superseded", 5, ["2", "4", "8", "16"])


@pytest.mark.parametrize(("error", "reason"), [
    ("invalid cron.add params: job agentId outside caller scope", "add-invalid"),
    ("gateway closed (1006): no close reason", "add-gateway"),
    ("exit=124", "add-timeout"),
    ("a chat id 123456789 in an error of the product", "add-other"),
])
def test_any_other_error_of_an_add_fails_at_once_with_a_code(tmp_path, error, reason):
    """The reason is a code of a fixed set: no text of the error reaches the
    line."""
    out, count, waits = add_with(tmp_path, [error])
    assert (out, count, waits) == (f"failed {reason}", 1, [])


# The retry of the seed adds of the labs (add_retrying), on a stand-in
# command: no Docker.
def seed_with(tmp_path, errors):
    calls = tmp_path / "calls"
    script = tmp_path / "add.sh"
    script.write_text("\n".join([
        f"echo x >> {calls}",
        f"n=$(wc -l < {calls})",
        *[f'if [ "$n" = {i} ]; then echo "{e}" >&2; exit 1; fi' for i, e in enumerate(errors, 1)],
        "echo added",
    ]))
    pauses = []
    try:
        result = add_retrying(["sh", str(script)], pause=pauses.append)
        out = result.stdout.strip()
    except AssertionError:
        out = "failed"
    return out, len(calls.read_text().splitlines()), pauses


def test_a_seed_add_tries_again_while_the_publication_is_superseded(tmp_path):
    assert seed_with(tmp_path, [SUPERSEDED, SUPERSEDED]) == ("added", 3, [2, 4])


def test_a_seed_add_stops_after_five_tries(tmp_path):
    assert seed_with(tmp_path, [SUPERSEDED] * 6) == ("failed", 5, [2, 4, 8, 16])


def test_any_other_error_of_a_seed_add_fails_at_once(tmp_path):
    assert seed_with(tmp_path, ["invalid cron.add params: job agentId outside caller scope"]) == ("failed", 1, [])
