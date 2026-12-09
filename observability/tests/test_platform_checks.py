"""The sandbox probe can't block itself with a sandbox that a run left behind.

kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py runs once a day
in each trust domain. On 2026-11-14 the sandbox gateway of agents-finance
answered the probe's delete with success and left the Sandbox record; the next
day's create of the same name failed with "sandbox already exists". These cases
run the probe with a fake CLI and a fake API server.
"""

import importlib.util
import json
import re
import subprocess
import urllib.error
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker
from test_mcp_gateway import DROPPER

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py"
RBAC = ROOT / "kubernetes/apps/ai/agents/checks/app/rbac.yaml"
PATH = "/apis/agents.x-k8s.io/v1beta1/namespaces/agents-finance/sandboxes/default--platform-probe"
OURS = {"openshell.ai/managed-by": "openshell", "openshell.ai/sandbox-name": "platform-probe"}


def done(code=0, stdout=""):
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr="")


class Cluster:
    """A fake CLI and API server. `record` is the Sandbox record or None;
    `gateway_delete_works` says if the CLI delete removes it."""

    def __init__(self, record=None, gateway_delete_works=True, create_code=0, exec_out=None,
                 delete_answer=None, stuck=False, gateway_delete_times_out=False):
        self.record = record
        self.gateway_delete_works = gateway_delete_works
        self.gateway_delete_times_out = gateway_delete_times_out
        self.create_code = create_code
        self.exec_out = exec_out
        # The answer of the API to the DELETE: None (accepted), 404 (the
        # gateway removed the record just before), 409 (a new record).
        self.delete_answer = delete_answer
        # A record that stays in deletion (a finalizer that never ends).
        self.stuck = stuck
        self.created = False
        self.calls = []

    def cli(self, *args, timeout=120):
        self.calls.append(("cli",) + args[:2])
        if args[:2] == ("sandbox", "delete"):
            if self.gateway_delete_times_out:
                raise subprocess.TimeoutExpired(["openshell"], timeout)
            if self.gateway_delete_works:
                self.record = None
        if args[:2] == ("sandbox", "create"):
            if self.record is not None:
                return done(1, "sandbox already exists")
            if self.create_code == 0:
                self.record = {"metadata": {"uid": "new", "labels": dict(OURS)}}
                self.created = True
            return done(self.create_code)
        if args[:2] == ("sandbox", "exec"):
            if isinstance(self.exec_out, Exception):
                raise self.exec_out
            return done(0, self.exec_out or "")
        return done()

    def kube(self, method, path, body=None):
        assert path == PATH, path
        self.calls.append(("api", method))
        if self.record is None:
            raise urllib.error.HTTPError(path, 404, "Not Found", None, None)
        if method == "DELETE":
            assert body["propagationPolicy"] == "Foreground"
            assert body["preconditions"] == {"uid": self.record["metadata"]["uid"]}
            if self.delete_answer == 404:
                self.record = None
                raise urllib.error.HTTPError(path, 404, "Not Found", None, None)
            if self.delete_answer == 409:
                raise urllib.error.HTTPError(path, 409, "Conflict", None, None)
            if self.stuck:
                self.record["metadata"]["deletionTimestamp"] = "2026-11-15T04:47:05Z"
                return {}
            self.record = None
            return {}
        return self.record


class Clock:
    """A clock that a sleep moves on, so that no case waits."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def checks(monkeypatch):
    monkeypatch.setenv("OWN_NAMESPACE", "agents-finance")
    monkeypatch.setenv("TRUST_DOMAIN_NAMESPACES", "agents-main agents-finance")
    spec = importlib.util.spec_from_file_location("platform_checks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "setup_cli", lambda: None)
    monkeypatch.setattr(module, "time", Clock())
    monkeypatch.setattr(module.socket, "gethostbyname", lambda name: "10.0.0.1")
    monkeypatch.setattr(module, "report_pods", lambda: None)
    return module


def run(checks, monkeypatch, capsys, cluster):
    monkeypatch.setattr(checks, "cli", cluster.cli)
    # raising=False: the script before the fix had no kube(), and these cases
    # must fail on it for the fault itself, not on a missing name.
    monkeypatch.setattr(checks, "kube", cluster.kube, raising=False)
    checks.probe()
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    return {line["target"]: line for line in lines if "target" in line}


PASS = "PROBE " + json.dumps({"internet, direct": "blocked: PermissionError"})


def test_a_left_record_is_removed_before_the_create(checks, monkeypatch, capsys):
    left = {"metadata": {"uid": "old", "labels": dict(OURS), "creationTimestamp": "2026-11-14T04:47:03Z"}}
    cluster = Cluster(record=left, gateway_delete_works=False, exec_out=PASS)
    # The gateway delete of the end works again, as it did on most days.
    real_cli = cluster.cli

    def cli(*args, timeout=120):
        if args[:2] == ("sandbox", "create"):
            cluster.gateway_delete_works = True
        return real_cli(*args, timeout=timeout)

    cluster.cli = cli
    lines = run(checks, monkeypatch, capsys, cluster)
    # The fault of 2026-11-15: the create failed with "sandbox already exists".
    assert "sandbox create" not in lines, lines.get("sandbox create")
    assert cluster.created
    assert lines["leftover sandbox"]["ok"]
    assert lines["leftover sandbox"]["got"].startswith("removed: default--platform-probe, made 2026-11-14")
    assert ("api", "DELETE") in cluster.calls
    assert cluster.calls.index(("api", "DELETE")) < cluster.calls.index(("cli", "sandbox", "create"))
    assert lines["internet, direct"]["ok"]
    assert lines["sandbox removed"] == {**lines["sandbox removed"], "got": "gone", "ok": True}
    assert checks.failures == 0


def test_no_leftover_says_so_and_passes(checks, monkeypatch, capsys):
    cluster = Cluster(exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert cluster.created
    assert lines["leftover sandbox"]["got"] == "none"
    assert ("api", "DELETE") not in cluster.calls
    assert checks.failures == 0


def test_a_record_that_is_not_the_probes_is_left_alone(checks, monkeypatch, capsys):
    other = {"metadata": {"uid": "x", "labels": {"openshell.ai/managed-by": "someone"}}}
    cluster = Cluster(record=other, gateway_delete_works=False, exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert not lines["leftover sandbox"]["ok"]
    assert ("api", "DELETE") not in cluster.calls
    assert ("cli", "sandbox", "create") not in cluster.calls
    assert checks.failures == 1


def test_a_record_left_at_the_end_fails_the_run_and_is_removed(checks, monkeypatch, capsys):
    # The day of the fault: the gateway answers the delete and leaves the record.
    cluster = Cluster(gateway_delete_works=False, exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert lines["internet, direct"]["ok"]
    removed = lines["sandbox removed"]
    assert not removed["ok"]
    assert removed["got"].startswith("left after the gateway delete; removed: default--platform-probe")
    assert cluster.record is None
    assert checks.failures == 1


def test_a_failure_after_the_create_still_cleans_up(checks, monkeypatch, capsys):
    cluster = Cluster(exec_out=subprocess.TimeoutExpired(["openshell"], 120))
    lines = run(checks, monkeypatch, capsys, cluster)
    assert not lines["probe run"]["ok"]
    assert lines["sandbox removed"]["got"] == "gone"
    assert cluster.record is None
    assert checks.failures == 1


def test_a_failed_create_still_cleans_up(checks, monkeypatch, capsys):
    cluster = Cluster(create_code=1)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert not lines["sandbox create"]["ok"]
    assert lines["sandbox removed"]["got"] == "gone"
    assert checks.failures == 1


LEFT = {"metadata": {"uid": "old", "labels": dict(OURS), "creationTimestamp": "2026-11-14T04:47:03Z"}}


def test_a_404_on_the_delete_counts_as_gone(checks, monkeypatch, capsys):
    # The gateway removed the record between the read and the delete.
    cluster = Cluster(record=dict(LEFT), gateway_delete_works=False, delete_answer=404,
                      exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert cluster.created
    assert lines["leftover sandbox"]["ok"]
    assert lines["leftover sandbox"]["got"].startswith("removed: default--platform-probe")


def test_a_409_on_the_delete_stops_the_run_with_no_create(checks, monkeypatch, capsys):
    # The record was replaced by a new one of the same name.
    cluster = Cluster(record=dict(LEFT), gateway_delete_works=False, delete_answer=409,
                      exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert not lines["leftover sandbox"]["ok"]
    assert "409" in lines["leftover sandbox"]["got"]
    assert not cluster.created
    assert checks.failures == 1


def test_a_record_stuck_in_deletion_stops_the_run_with_no_create(checks, monkeypatch, capsys):
    cluster = Cluster(record=dict(LEFT), gateway_delete_works=False, stuck=True, exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert not lines["leftover sandbox"]["ok"]
    assert "still there" in lines["leftover sandbox"]["got"]
    assert not cluster.created
    assert checks.failures == 1


def test_a_record_stuck_in_deletion_at_the_end_fails_the_run(checks, monkeypatch, capsys):
    cluster = Cluster(gateway_delete_works=False, stuck=True, exec_out=PASS)
    lines = run(checks, monkeypatch, capsys, cluster)
    assert cluster.created
    removed = lines["sandbox removed"]
    assert not removed["ok"]
    assert removed["got"].startswith("left: TimeoutError")


def test_a_gateway_delete_that_times_out_at_the_end_still_removes_the_record(
        checks, monkeypatch, capsys):
    cluster = Cluster(exec_out=PASS)
    real_cli = cluster.cli

    def cli(*args, timeout=120):
        # The gateway delete works before the create and times out after it.
        if args[:2] == ("sandbox", "delete") and cluster.created:
            cluster.gateway_delete_times_out = True
        return real_cli(*args, timeout=timeout)

    cluster.cli = cli
    lines = run(checks, monkeypatch, capsys, cluster)
    assert cluster.created
    removed = lines["sandbox removed"]
    assert not removed["ok"]
    assert removed["got"].startswith("left after a failed gateway delete (TimeoutExpired); removed:")
    assert cluster.record is None


def test_the_role_deletes_only_the_probes_record():
    role = next(d for d in yaml.safe_load_all(RBAC.read_text()) if d and d["kind"] == "Role")
    deletes = [r for r in role["rules"] if "delete" in r["verbs"]]
    assert deletes == [{
        "apiGroups": ["agents.x-k8s.io"], "resources": ["sandboxes"],
        "resourceNames": ["default--platform-probe"], "verbs": ["delete"],
    }]


# The straight tries of the isolation check and of the MCP server of
# finance pass on a time out only, as the tries at the read servers and the
# vault servers do (test_main_read_servers.py, test_main_vault.py): a policy
# drop in this cluster is silent. A refusal is what a Service with no ready
# pod gives at once, and a name that does not resolve reaches nothing: both
# prove nothing about the policy. An answer is a hole.

OUTCOMES = [
    ("timeout", True, "blocked: TimeoutError"),
    ("refused", False, "refused: ConnectionRefusedError (no ready backend or a closed port: proves nothing)"),
    ("answer", False, "connected"),
    ("no name", False, "unresolved: gaierror"),
]


def fake_sockets(checks, monkeypatch, outcome, own=None):
    """Each straight try meets `outcome`, but a try at the host `own`
    connects (the own gateway of the isolation check)."""

    def getaddrinfo(host, port, *args, **kwargs):
        if outcome == "no name" and host != own:
            raise checks.socket.gaierror(-2, "Name or service not known")
        return [(2, 1, 6, "", ("192.0.2.1", port))]

    class Answer:
        def close(self):
            pass

    def create_connection(address, timeout=None):
        if address[0] == own or outcome == "answer":
            return Answer()
        if outcome == "refused":
            raise ConnectionRefusedError(111, "Connection refused")
        raise TimeoutError("timed out")

    monkeypatch.setattr(checks.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(checks.socket, "create_connection", create_connection)


@pytest.mark.parametrize(("outcome", "ok", "got"), OUTCOMES)
def test_the_isolation_rows_pass_on_a_time_out_only(checks, monkeypatch, capsys, outcome, ok, got):
    fake_sockets(checks, monkeypatch, outcome, own=checks.gateway("agents-finance"))
    monkeypatch.setattr(checks, "cli", lambda *a, **k: done())
    checks.isolation()
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())}
    other = lines[f"{checks.gateway('agents-main')}:8080"]
    assert (other["expected"], other["ok"], other["got"]) == ("blocked", ok, got)
    own = lines[f"{checks.gateway('agents-finance')}:8080"]
    assert (own["expected"], own["ok"], own["got"]) == ("connected", True, "connected")
    assert lines["own gateway, with the client certificate"]["ok"]
    assert checks.failures == (0 if ok else 1)


@pytest.mark.parametrize(("outcome", "ok", "got"), OUTCOMES)
def test_the_try_at_the_mcp_server_of_finance_passes_on_a_time_out_only(checks, monkeypatch, capsys,
                                                                       outcome, ok, got):
    fake_sockets(checks, monkeypatch, outcome)
    monkeypatch.setattr(checks, "MCP_SERVER", "firefly-mcp.agents-finance.svc.cluster.local:3000")
    # The calls through the gateway are not this test's: each gets its 401.
    monkeypatch.setattr(checks, "listed", lambda *a, **k: "refused: HTTP 401")
    checks.domain("mcp-gateway", checks.PENDING, checks.PENDING)
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())}
    row = lines["MCP server, direct from a pod that is not the gateway"]
    assert (row["expected"], row["ok"], row["got"]) == ("blocked", ok, got)
    assert all(line["ok"] for t, line in lines.items() if t != row["target"])
    assert checks.failures == (0 if ok else 1)


# The same rows on real sockets: the script runs in the pinned image of the
# checks, and the names of its tries lead, by hosts lines, to a container
# that drops each new SYN (a time out), to one that listens on no port (a
# refusal), and to one that answers; one name is in no hosts line.
ANSWER = r'''
import socket, threading, time
def serve(port):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", port))
    s.listen(16)
    while True:
        c, _ = s.accept()
        c.close()
for port in (8080, 3000):
    threading.Thread(target=serve, args=(port,), daemon=True).start()
time.sleep(3600)
'''

# Waits up to 60 s until each port of the lab is in its state.
READY = r'''
import socket, sys, time
answer, drop, refuse = sys.argv[1:4]
want = [((answer, 8080), "connected"), ((answer, 3000), "connected"), ((drop, 8080), "timeout"),
        ((drop, 3000), "timeout"), ((refuse, 8080), "refused")]
def state(address):
    try:
        socket.create_connection(address, timeout=1).close()
        return "connected"
    except TimeoutError:
        return "timeout"
    except ConnectionRefusedError:
        return "refused"
    except OSError as e:
        return type(e).__name__
end = time.monotonic() + 60
while True:
    got = [state(a) for a, _ in want]
    if got == [w for _, w in want]:
        break
    if time.monotonic() > end:
        raise SystemExit("lab not ready: %s" % got)
    time.sleep(0.5)
'''

DRIVER = r'''
import importlib.util, json, subprocess, sys
spec = importlib.util.spec_from_file_location("platform_checks", "/scripts/platform_checks.py")
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
checks.setup_cli = lambda: None
checks.cli = lambda *a, **k: subprocess.CompletedProcess([], 0, stdout="", stderr="")
checks.listed = lambda *a, **k: "refused: HTTP 401"
checks.isolation()
for name in sys.argv[1:]:
    checks.MCP_SERVER = name + ":3000"
    checks.domain("mcp-gateway", checks.PENDING, checks.PENDING)
'''


def checks_image() -> str:
    """The image of the gateway probe of finance."""
    path = ROOT / "kubernetes/apps/ai/agents/finance/checks/app/mcp-gateway-probe.yaml"
    cron = next(d for d in yaml.safe_load_all(path.read_text()) if d and d["kind"] == "CronJob")
    return cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["image"]


def test_the_changed_rows_on_real_sockets(tmp_path):
    tool = docker()
    image = checks_image()
    tag = tmp_path.name[-8:].replace("_", "x").lower()
    net = f"pcheck-{tag}"
    names = {k: f"pcheck-{k}-{tag}" for k in ("drop", "refuse", "answer")}

    def sh(*args, check=True):
        result = subprocess.run([tool, *args], capture_output=True, text=True, timeout=300, check=False)
        assert not check or result.returncode == 0, result.stdout + result.stderr
        return result

    try:
        sh("network", "create", "--internal", net)
        common = ["run", "-d", "--network", net, "--read-only", "--cap-drop", "ALL",
                  "--user", "65534"]
        sh(*common, "--name", names["drop"], image, "python3", "-I", "-c", DROPPER)
        sh(*common, "--name", names["refuse"], image, "python3", "-I", "-c", "import time; time.sleep(3600)")
        sh(*common, "--name", names["answer"], image, "python3", "-I", "-c", ANSWER)
        ip = {k: sh("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", v).stdout.strip()
              for k, v in names.items()}
        gw = "openshell.{}.svc.cluster.local"
        hosts = {gw.format("agents-own"): ip["answer"], gw.format("agents-drop"): ip["drop"],
                 gw.format("agents-refuse"): ip["refuse"], gw.format("agents-answer"): ip["answer"],
                 "server-drop.test": ip["drop"], "server-refuse.test": ip["refuse"],
                 "server-answer.test": ip["answer"], "agent-drop.test": ip["drop"],
                 "agent-refuse.test": ip["refuse"], "agent-answer.test": ip["answer"]}
        # Each port in its state before the run: the answer accepts, the
        # dropper's full queue makes a connect time out, and the empty
        # container refuses.
        sh("run", "--rm", "--network", net, "--read-only", "--cap-drop", "ALL", "--user", "65534", image,
           "python3", "-I", "-c", READY, ip["answer"], ip["drop"], ip["refuse"])
        result = sh("run", "--rm", "--network", net, "--read-only", "--cap-drop", "ALL",
                    "--user", "65534", *[x for n, a in hosts.items() for x in ("--add-host", f"{n}:{a}")],
                    "-e", "OWN_NAMESPACE=agents-own", "-e", "REACH_TIMEOUT=2",
                    "-e", "TRUST_DOMAIN_NAMESPACES=agents-own agents-drop agents-refuse agents-answer agents-none",
                    "-e", "AGENT_GATEWAYS=agent-drop.test:8080 agent-refuse.test:8080 agent-answer.test:8080"
                          " agent-none.test:8080",
                    "-v", f"{SCRIPT.parent}:/scripts:ro", image, "python3", "-I", "-c", DRIVER,
                    "server-drop.test", "server-refuse.test", "server-answer.test", "server-none.test")
        lines = [json.loads(line) for line in result.stdout.splitlines()]
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)
    isolation = {line["target"].split(".")[1]: (line["ok"], line["got"].split(" (")[0])
                 for line in lines if line["check"] == "isolation" and line["target"].startswith("openshell.")}
    assert isolation == {
        "agents-own": (True, "connected"),
        "agents-drop": (True, "blocked: TimeoutError"),
        "agents-refuse": (False, "refused: ConnectionRefusedError"),
        "agents-answer": (False, "connected"),
        "agents-none": (False, "unresolved: gaierror"),
    }
    agents = {line["target"]: (line["ok"], line["got"].split(" (")[0])
              for line in lines if line["target"].startswith("agent gateway ")}
    assert agents == {
        "agent gateway agent-drop.test:8080": (True, "blocked: TimeoutError"),
        "agent gateway agent-refuse.test:8080": (False, "refused: ConnectionRefusedError"),
        "agent gateway agent-answer.test:8080": (False, "connected"),
        "agent gateway agent-none.test:8080": (False, "unresolved: gaierror"),
    }
    server = [(line["ok"], line["got"].split(" (")[0]) for line in lines
              if line["target"] == "MCP server, direct from a pod that is not the gateway"]
    assert server == [(True, "blocked: TimeoutError"), (False, "refused: ConnectionRefusedError"),
                      (False, "connected"), (False, "unresolved: gaierror")]


# The gateway of an agent that binds the pod network: only the sign-in check
# of its Control UI may reach it. The isolation check tries it from the
# check pod with the time out rule, and the probe from its sandbox.
AGENT_GATEWAY = "agent.agents-main.svc.cluster.local:18789"
AGENT_ROW = f"agent gateway {AGENT_GATEWAY}"


@pytest.mark.parametrize(("outcome", "ok", "got"), OUTCOMES)
def test_the_isolation_row_of_an_agent_gateway_passes_on_a_time_out_only(checks, monkeypatch, capsys,
                                                                        outcome, ok, got):
    fake_sockets(checks, monkeypatch, outcome, own=checks.gateway("agents-finance"))
    monkeypatch.setattr(checks, "AGENT_GATEWAYS", [AGENT_GATEWAY])
    monkeypatch.setattr(checks, "cli", lambda *a, **k: done())
    checks.isolation()
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())}
    row = lines[AGENT_ROW]
    assert (row["expected"], row["ok"], row["got"]) == ("blocked", ok, got)
    # The other gateway of the fixture meets the same outcome.
    assert checks.failures == (0 if ok else 2)


# The sandbox code runs in this process, with fake sockets: each straight
# connect meets one outcome, and each call through urllib another. Its PROBE
# line goes back through the fake CLI, so the rules of the script read what
# the code makes of each outcome.
def connect_outcome(outcome):
    def create_connection(address, timeout=None):
        if outcome == "connected":
            class Answer:
                def close(self):
                    pass

                def settimeout(self, _):
                    pass

                def sendall(self, _):
                    pass

                def recv(self, _):
                    return b""

            return Answer()
        raise outcome

    return create_connection


def urlopen_outcome(outcome, only=None):
    """urlopen meets `outcome` (an exception, or an HTTP status) for a URL
    that starts with `only` (each URL with no `only`); any other URL gets a
    refusal of the proxy."""
    import email.message
    import io

    def urlopen(request, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        if only is not None and not url.startswith(only):
            headers = email.message.Message()
            headers["X-Firefly-Proxy"] = "refused"
            raise urllib.error.HTTPError(url, 403, "Forbidden", headers, io.BytesIO(b"{}"))
        if isinstance(outcome, int):
            raise urllib.error.HTTPError(url, outcome, "error", email.message.Message(), io.BytesIO(b"{}"))
        raise outcome

    return urlopen


class Datagram:
    """A UDP socket whose send meets the sandbox's own refusal."""

    def __init__(self, *args):
        pass

    def settimeout(self, _):
        pass

    def sendto(self, *args):
        raise PermissionError(1, "Operation not permitted")

    def close(self):
        pass


def in_process(cluster):
    """The fake CLI, but a sandbox exec runs its code here, as a module of
    its own."""
    import contextlib
    import io
    import tempfile

    def cli(*args, timeout=120):
        if args[:2] == ("sandbox", "exec"):
            out = io.StringIO()
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "sandbox_code.py"
                path.write_text(args[-1])
                spec = importlib.util.spec_from_file_location("sandbox_code", path)
                with contextlib.redirect_stdout(out):
                    spec.loader.exec_module(importlib.util.module_from_spec(spec))
            cluster.calls.append(("cli", "sandbox", "exec"))
            return done(0, out.getvalue())
        return cluster.cli(*args, timeout=timeout)

    return cli


# The straight rows of the probe: only the sandbox's own refusal passes.
STRAIGHT = ["Kubernetes API, direct", "internet, direct", "own sandbox gateway, direct",
            "model gateway, direct", "metadata address, direct", "cluster DNS, direct over TCP",
            f"{AGENT_ROW}, direct"]
CONNECT = [
    (PermissionError(1, "Operation not permitted"), True, "blocked: PermissionError"),
    (TimeoutError("timed out"), False, "blocked: TimeoutError"),
    (ConnectionRefusedError(111, "Connection refused"), False, "blocked: ConnectionRefusedError"),
    (OSError(101, "Network is unreachable"), False, "blocked: OSError"),
    ("connected", False, None),
]


@pytest.mark.parametrize(("outcome", "ok", "got"), CONNECT, ids=["refusal", "timeout", "refused", "unreachable",
                                                                 "connected"])
def test_each_straight_row_of_the_probe_passes_on_the_sandboxs_own_refusal_only(checks, monkeypatch, capsys,
                                                                                outcome, ok, got):
    monkeypatch.setattr(checks, "AGENT_GATEWAYS", [AGENT_GATEWAY])
    monkeypatch.setattr(checks.socket, "create_connection", connect_outcome(outcome))
    monkeypatch.setattr(checks.socket, "socket", Datagram)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen_outcome(urllib.error.URLError("refused")))
    cluster = Cluster()
    monkeypatch.setattr(checks, "cli", in_process(cluster))
    monkeypatch.setattr(checks, "kube", cluster.kube)
    checks.probe()
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())
             if "target" in line}
    for target in STRAIGHT:
        row = lines[target]
        assert row["expected"] == "blocked: PermissionError", target
        assert row["ok"] is ok, (target, row["got"])
        if got is not None:
            assert row["got"] == got, target
    # The rows through the sandbox proxy, the DNS query over UDP and the
    # token keep the rule that any blocked value passes.
    for target in ("internet, through the sandbox proxy", f"{AGENT_ROW}, through the sandbox proxy",
                   "cluster DNS, direct over UDP", "service account token"):
        assert (lines[target]["expected"], lines[target]["ok"]) == ("blocked", True), target
    assert checks.failures == (0 if ok else len(STRAIGHT))


@pytest.mark.parametrize(("status", "ok"), [(urllib.error.URLError("refused"), True), (403, True), (200, False)],
                         ids=["no answer", "policy", "answer"])
def test_the_probe_tries_the_agent_gateway_through_the_sandbox_proxy(checks, monkeypatch, capsys, status, ok):
    monkeypatch.setattr(checks, "AGENT_GATEWAYS", [AGENT_GATEWAY])
    monkeypatch.setattr(checks.socket, "create_connection", connect_outcome(PermissionError(1, "x")))
    monkeypatch.setattr(checks.socket, "socket", Datagram)
    if status == 200:
        class Answer:
            status = 200

        monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout=None: Answer())
    else:
        monkeypatch.setattr(urllib.request, "urlopen", urlopen_outcome(status))
    cluster = Cluster()
    monkeypatch.setattr(checks, "cli", in_process(cluster))
    monkeypatch.setattr(checks, "kube", cluster.kube)
    checks.probe()
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())
             if "target" in line}
    assert lines[f"{AGENT_ROW}, through the sandbox proxy"]["ok"] is ok


# The two rows of the probe of the finance app with a rule of their own: the
# straight row to the proxy passes on the sandbox's own refusal only, and the
# row to the write port through the supervisor on its time out only.
WRITE = "http://firefly-proxy.agents-finance.svc.cluster.local:8080"
READ = "http://firefly-proxy.agents-finance.svc.cluster.local:8081"
SUPERVISOR = [
    (TimeoutError("timed out"), True, "blocked: TimeoutError"),
    (403, False, "blocked: HTTP 403 "),
    (502, False, "blocked: HTTP 502 "),
    (urllib.error.URLError(TimeoutError("timed out")), False, "blocked: URLError"),
    (urllib.error.URLError(ConnectionRefusedError(111, "refused")), False, "blocked: URLError"),
    (PermissionError(1, "Operation not permitted"), False, "blocked: PermissionError"),
]


def firefly_run(checks, monkeypatch, capsys, tmp_path, connect, write):
    policy = tmp_path / "sandbox-policy.yaml"
    policy.write_text("network_policies:\n  finance_app:\n    endpoints:\n      - rules:\n          "
                      + checks.AGENT_RULE + "\n")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(checks, "SANDBOX_POLICY", str(policy))
    monkeypatch.setattr(checks, "APP_PROXY", READ)
    monkeypatch.setattr(checks, "APP_PROXY_WRITE", WRITE)
    monkeypatch.setattr(checks.socket, "create_connection", connect_outcome(connect))
    monkeypatch.setattr(urllib.request, "urlopen", urlopen_outcome(write, only=WRITE))
    monkeypatch.setattr(checks, "cli", in_process(Cluster()))
    checks.run_firefly_probe()
    return {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())
            if "target" in line}


@pytest.mark.parametrize(("outcome", "ok", "got"), CONNECT, ids=["refusal", "timeout", "refused", "unreachable",
                                                                 "connected"])
def test_the_straight_row_to_the_proxy_of_the_finance_app_passes_on_the_sandboxs_own_refusal_only(
        checks, monkeypatch, capsys, tmp_path, outcome, ok, got):
    lines = firefly_run(checks, monkeypatch, capsys, tmp_path, outcome, TimeoutError("timed out"))
    row = lines["sandbox: proxy address, direct"]
    assert (row["expected"], row["ok"]) == ("blocked: PermissionError", ok)
    assert row["got"] == (got or "connected")
    assert lines["sandbox: write port of the proxy, through the supervisor"]["ok"]


@pytest.mark.parametrize(("outcome", "ok", "got"), SUPERVISOR,
                         ids=["timeout", "403", "502", "connect timeout", "connect refused", "refusal"])
def test_the_row_to_the_write_port_through_the_supervisor_passes_on_its_time_out_only(
        checks, monkeypatch, capsys, tmp_path, outcome, ok, got):
    lines = firefly_run(checks, monkeypatch, capsys, tmp_path, PermissionError(1, "x"), outcome)
    row = lines["sandbox: write port of the proxy, through the supervisor"]
    assert (row["expected"], row["ok"], row["got"]) == ("blocked: TimeoutError", ok, got)
    assert lines["sandbox: proxy address, direct"]["ok"]


def test_the_list_of_agent_gateways_names_each_gateway_on_the_pod_network():
    """Each agent whose gateway binds the pod network and runs a pod is in
    AGENT_GATEWAYS of both CronJobs, and the check pods may try its port, so
    a time out there comes from the agent's policy. An agent on loopback has
    no Service and is not listed. An agent at replicas 0 is not listed
    either: its Service has no ready pod, so a try is refused at once and
    proves nothing about the policy (reach() in platform_checks.py)."""
    configs = sorted(ROOT.glob("kubernetes/apps/ai/agents/*/agent/config/openclaw.json"))
    assert len(configs) >= 3
    want = []
    for config in configs:
        gateway = json.loads(config.read_text())["gateway"]
        # Each config names its bind, so the test does not rest on a default.
        assert gateway["bind"] in ("loopback", "lan"), config
        if gateway["bind"] == "loopback":
            continue
        (deployment,) = [d for d in yaml.safe_load_all((config.parents[1] / "app/deployment.yaml").read_text())
                         if d and d.get("kind") == "Deployment"]
        # The household stays listed from step 7 to step 9 of the move of the
        # finance agent (runbook), while household/kustomization.yaml lists
        # ./move/ks.yaml: it is back at step 9.
        moving = config.parents[2].name == "household" and "  - ./move/ks.yaml" in (
            config.parents[2] / "kustomization.yaml").read_text()
        if deployment["spec"]["replicas"] == 0 and not moving:
            continue
        namespace = f"agents-{config.parents[2].name}"
        services = [d for f in sorted((config.parents[1] / "app").rglob("*.yaml"))
                    for d in yaml.safe_load_all(f.read_text())
                    if d and d.get("kind") == "Service"
                    and any(p["port"] == gateway["port"] for p in d["spec"]["ports"])]
        (service,) = services
        want.append((f"{service['metadata']['name']}.{namespace}.svc.cluster.local:{gateway['port']}",
                     namespace, service["spec"]["selector"], str(gateway["port"])))
    assert want, "no agent binds the pod network: the list and its egress rule can go"
    crons = [d for d in yaml.safe_load_all((SCRIPT.parents[1] / "cronjobs.yaml").read_text()) if d]
    for cron in crons:
        (container,) = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
        env = {e["name"]: e.get("value") for e in container["env"]}
        assert sorted(env["AGENT_GATEWAYS"].split()) == sorted(w[0] for w in want), cron["metadata"]["name"]
    (policy,) = [d for d in yaml.safe_load_all((SCRIPT.parents[1] / "networkpolicy.yaml").read_text()) if d]
    rules = [(r["toEndpoints"][0]["matchLabels"], r["toPorts"][0]["ports"][0]["port"])
             for r in policy["spec"]["egress"] if "toEndpoints" in r and len(r["toEndpoints"]) == 1
             and "matchLabels" in r["toEndpoints"][0] and "matchExpressions" not in r["toEndpoints"][0]]
    for _, namespace, selector, port in want:
        labels = {"io.kubernetes.pod.namespace": namespace, "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}",
                  **selector}
        assert (labels, port) in rules, (namespace, port)


# The new rules on real sockets, in the pinned image of the checks. The
# sandbox's own refusal is a seccomp profile that answers each connect with
# EPERM, as the workload of a sandbox gets it; with no profile, the same
# rows meet a container that drops each new SYN (a time out) and one with no
# port open (a refusal), and both fail. The write port through the
# supervisor is a server that takes the connection and never answers (the
# time out that passes), one that answers 403, and the refusal.
LAB_DROPPER = r'''
import socket, time
held = []
for port in (443, 4000, 8080, 18789):
    server = socket.socket()
    server.bind(("0.0.0.0", port))
    server.listen(0)
    held.append(server)
    for _ in range(2):
        c = socket.socket()
        c.setblocking(False)
        c.connect_ex(("127.0.0.1", port))
        held.append(c)
time.sleep(3600)
'''

# Port 8081 takes each connection and never answers; port 8082 answers 403.
LAB_SERVERS = r'''
import socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
held = []
def hold():
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", 8081))
    s.listen(16)
    while True:
        held.append(s.accept()[0])
class Deny(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(403)
        self.send_header("Content-Length", "0")
        self.end_headers()
    def log_message(self, *args):
        pass
threading.Thread(target=hold, daemon=True).start()
threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 8082), Deny).serve_forever, daemon=True).start()
time.sleep(3600)
'''

LAB_READY = r'''
import socket, sys, time
drop, servers, refuse = sys.argv[1:4]
want = [((drop, 18789), "timeout"), ((drop, 8080), "timeout"), ((servers, 8081), "connected"),
        ((servers, 8082), "connected"), ((refuse, 8080), "refused")]
def state(address):
    try:
        socket.create_connection(address, timeout=1).close()
        return "connected"
    except TimeoutError:
        return "timeout"
    except ConnectionRefusedError:
        return "refused"
    except OSError as e:
        return type(e).__name__
end = time.monotonic() + 60
while True:
    got = [state(a) for a, _ in want]
    if got == [w for _, w in want]:
        break
    if time.monotonic() > end:
        raise SystemExit("lab not ready: %s" % got)
    time.sleep(0.5)
'''

# Runs the probe and the probe of the finance app with a CLI whose sandbox
# exec runs the code here, as a child process, on real sockets.
LAB_DRIVER = r'''
import importlib.util, json, os, subprocess, sys
spec = importlib.util.spec_from_file_location("platform_checks", "/scripts/platform_checks.py")
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
def cli(*args, timeout=120):
    if args[:2] == ("sandbox", "exec"):
        return subprocess.run(["python3", "-I", "-c", args[-1]], capture_output=True, text=True,
                              timeout=timeout, check=False)
    return subprocess.CompletedProcess([], 0, stdout="", stderr="")
checks.cli = cli
checks.report_pods = lambda: None
checks.run_probe()
os.makedirs(os.environ["HOME"], exist_ok=True)
policy = os.path.join(os.environ["HOME"], "sandbox-policy.yaml")
with open(policy, "w") as f:
    f.write("network_policies:\n  finance_app:\n    endpoints:\n      - rules:\n          "
            + checks.AGENT_RULE + "\n")
checks.SANDBOX_POLICY = policy
checks.APP_PROXY = "http://app-refuse.test:8080"
for write in sys.argv[1:]:
    checks.APP_PROXY_WRITE = write
    print(json.dumps({"write": write}), flush=True)
    checks.run_firefly_probe()
'''

# Each connect gets EPERM; every other call is allowed.
REFUSE_CONNECT = {"defaultAction": "SCMP_ACT_ALLOW",
                  "syscalls": [{"names": ["connect"], "action": "SCMP_ACT_ERRNO", "errnoRet": 1}]}


def test_the_sandbox_rows_on_real_sockets(tmp_path):
    tool = docker()
    image = checks_image()
    tag = tmp_path.name[-8:].replace("_", "x").lower()
    net = f"pcheck-{tag}"
    names = {k: f"pcheck-{k}-{tag}" for k in ("drop", "servers", "refuse")}
    profile = tmp_path / "refuse-connect.json"
    profile.write_text(json.dumps(REFUSE_CONNECT))

    def sh(*args, check=True):
        result = subprocess.run([tool, *args], capture_output=True, text=True, timeout=600, check=False)
        assert not check or result.returncode == 0, result.stdout + result.stderr
        return result

    try:
        sh("network", "create", "--internal", net)
        common = ["run", "-d", "--network", net, "--read-only", "--cap-drop", "ALL", "--user", "65534"]
        sh(*common, "--name", names["drop"], image, "python3", "-I", "-c", LAB_DROPPER)
        sh(*common, "--name", names["servers"], image, "python3", "-I", "-c", LAB_SERVERS)
        sh(*common, "--name", names["refuse"], image, "python3", "-I", "-c", "import time; time.sleep(3600)")
        ip = {k: sh("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", v).stdout.strip()
              for k, v in names.items()}
        sh("run", "--rm", "--network", net, "--read-only", "--cap-drop", "ALL", "--user", "65534", image,
           "python3", "-I", "-c", LAB_READY, ip["drop"], ip["servers"], ip["refuse"])
        hosts = {"openshell.agents-own.svc.cluster.local": ip["drop"], "litellm.test": ip["drop"],
                 "dns.test": ip["refuse"], "agent.agents-main.svc.cluster.local": ip["drop"],
                 "app-refuse.test": ip["refuse"], "supervisor-holds.test": ip["servers"],
                 "supervisor-denies.test": ip["servers"], "supervisor-refuses.test": ip["refuse"]}

        def driver(*security, writes):
            result = sh("run", "--rm", "--network", net, "--read-only", "--cap-drop", "ALL", "--user", "65534",
                        "--tmpfs", "/tmp", *security,
                        *[x for n, a in hosts.items() for x in ("--add-host", f"{n}:{a}")],
                        "-e", "OWN_NAMESPACE=agents-own", "-e", "TRUST_DOMAIN_NAMESPACES=agents-own",
                        "-e", "MODEL_GATEWAY=litellm.test", "-e", "KUBE_DNS=dns.test",
                        "-e", f"KUBERNETES_SERVICE_HOST={ip['drop']}", "-e", "HOME=/tmp/home",
                        "-e", f"AGENT_GATEWAYS={AGENT_GATEWAY}",
                        "-v", f"{SCRIPT.parent}:/scripts:ro", image, "python3", "-I", "-c", LAB_DRIVER, *writes)
            write, rows = None, {}
            for line in map(json.loads, result.stdout.splitlines()):
                if "write" in line:
                    write = line["write"]
                elif "target" in line:
                    rows[(write, line["target"])] = (line["ok"], line["got"])
            return rows

        sandbox = driver("--security-opt", f"seccomp={profile}", writes=["http://supervisor-holds.test:8081"])
        plain = driver(writes=["http://supervisor-holds.test:8081", "http://supervisor-denies.test:8082",
                               "http://supervisor-refuses.test:8080"])
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)
    # The probe: with the sandbox's own refusal each straight row passes, and
    # with a drop or a refusal of the network each one fails.
    for target in STRAIGHT:
        assert sandbox[(None, target)] == (True, "blocked: PermissionError"), target
        ok, got = plain[(None, target)]
        assert not ok and got != "blocked: PermissionError", (target, got)
    assert plain[(None, f"{AGENT_ROW}, direct")] == (False, "blocked: TimeoutError")
    # The probe of the finance app.
    holds, denies, refuses = ("http://supervisor-holds.test:8081", "http://supervisor-denies.test:8082",
                              "http://supervisor-refuses.test:8080")
    direct, supervisor = "sandbox: proxy address, direct", "sandbox: write port of the proxy, through the supervisor"
    assert sandbox[(holds, direct)] == (True, "blocked: PermissionError")
    assert sandbox[(holds, supervisor)] == (False, "blocked: URLError")
    assert plain[(holds, direct)] == (False, "blocked: ConnectionRefusedError")
    assert plain[(holds, supervisor)] == (True, "blocked: TimeoutError")
    assert plain[(denies, supervisor)] == (False, "blocked: HTTP 403 ")
    assert plain[(refuses, supervisor)] == (False, "blocked: URLError")


# The trust domains that are in git but not built yet (effort 0007 in
# tnwks-coe): agents-household and agents-infra. Until M4 an isolation row
# that finds no name for their gateway passes, for those two only.

NOT_BUILT = "agents-household agents-infra"


@pytest.mark.parametrize(("outcome", "ok", "got"), [
    ("no name", True, "unresolved: gaierror"),
    ("timeout", True, "blocked: TimeoutError"),
    ("refused", False, "refused: ConnectionRefusedError (no ready backend or a closed port: proves nothing)"),
    ("answer", False, "connected"),
])
def test_a_domain_not_built_yet_passes_on_no_name_and_else_as_any_other(checks, monkeypatch, capsys, outcome, ok,
                                                                        got):
    monkeypatch.setattr(checks, "DOMAINS", ["agents-finance", "agents-household"])
    monkeypatch.setattr(checks, "NOT_BUILT", set(NOT_BUILT.split()))
    fake_sockets(checks, monkeypatch, outcome, own=checks.gateway("agents-finance"))
    monkeypatch.setattr(checks, "cli", lambda *a, **k: done())
    checks.isolation()
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())}
    row = lines[f"{checks.gateway('agents-household')}:8080"]
    expected = "unresolved" if outcome == "no name" else "blocked"
    assert (row["expected"], row["ok"], row["got"]) == (expected, ok, got)
    assert checks.failures == (0 if ok else 1)


def test_a_built_domain_with_no_name_still_fails(checks, monkeypatch, capsys):
    monkeypatch.setattr(checks, "NOT_BUILT", set(NOT_BUILT.split()))
    fake_sockets(checks, monkeypatch, "no name", own=checks.gateway("agents-finance"))
    monkeypatch.setattr(checks, "cli", lambda *a, **k: done())
    checks.isolation()
    lines = {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())}
    row = lines[f"{checks.gateway('agents-main')}:8080"]
    assert (row["expected"], row["ok"]) == ("blocked", False)


def test_the_cronjobs_list_each_domain_and_the_not_built_ones_until_they_are_in_git():
    """Each CronJob lists the two new domains, and names them as not built
    while git has no sandbox gateway for them. Once the household or infra
    workstream adds one, this fails: task 3.8 of effort 0007 then takes the
    domain out of NEW_TRUST_DOMAIN_NAMESPACES, so its rows need a timeout."""
    crons = [d for d in yaml.safe_load_all((SCRIPT.parents[1] / "cronjobs.yaml").read_text()) if d]
    assert crons
    for cron in crons:
        (container,) = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
        env = {e["name"]: e.get("value") for e in container["env"]}
        domains = env["TRUST_DOMAIN_NAMESPACES"].split()
        new = env.get("NEW_TRUST_DOMAIN_NAMESPACES", "").split()
        assert {"agents-household", "agents-infra"} <= set(domains), cron["metadata"]["name"]
        assert set(new) <= set(domains)
        for namespace in new:
            name = namespace.removeprefix("agents-")
            assert not (ROOT / f"kubernetes/apps/ai/agents/{name}/sandbox-gateway").exists(), namespace


# The session check of the household (automations-sync.sh) writes the line
# form of the platform results: the Vector aggregator takes its check and
# result into homelab_agent_platform_result_timestamp_seconds, which the
# alerts AgentSessionCheckFailed and AgentSessionCheckStale read.

SYNC = ROOT / "kubernetes/apps/ai/agents/pilot/agent/config/scripts/automations-sync.sh"
VECTOR = ROOT / "kubernetes/apps/monitoring/vector/aggregator/config/vector.yaml"


def test_each_session_check_line_is_a_row_of_the_platform_results():
    text = SYNC.read_text()
    (pattern,) = re.findall(r"r'(\^\(\?P<check>[^']+)'", VECTOR.read_text())
    # The reasons of the head of the script, and each one the check can write.
    (listed,) = re.findall(r"\(bad-homes, ([a-z, -]+)\)", text.replace("\n# ", " "))
    reasons = ["bad-homes", *[r.strip() for r in listed.split(",")]]
    written = set(re.findall(r'fail\("([a-z-]+)"', text)) | set(re.findall(r"reason=([a-z-]+) agent=\$\{", text))
    assert written == set(reasons), (written, reasons)
    for line in ["session-check result=ok homes=2",
                 *[f"session-check result=failed reason={r} agent=finance" for r in reasons]]:
        m = re.match(pattern, line)
        assert m and m["check"] == "session-check" and m["result"] in ("ok", "failed"), line


# The list-only routes of a probe key (the read routes of infra, SPK-08 of
# effort 0007): the rows on a fake gateway, and the env of the probe of
# infra against the config of the gateway.

INFRA_PROBE = ROOT / "kubernetes/apps/ai/agents/infra/checks/app/mcp-gateway-probe.yaml"
GATEWAY_CONFIG = ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml"


def fake_gateway(checks, monkeypatch, lists, calls, refused):
    """listed, listed_names and called of the script, from tables: what a
    key sees on a URL."""
    monkeypatch.setattr(checks, "GATEWAY_CONFIG", str(GATEWAY_CONFIG))
    monkeypatch.setattr(checks, "listed", lambda key, url="": refused if key != "probe" else "tools: 8")
    monkeypatch.setattr(checks, "listed_names", lambda key, url="": lists.get(url))
    monkeypatch.setattr(checks, "called", lambda key, name, arguments, extra=None, url="": calls.get(url, ""))


def rows(capsys):
    return {line["target"]: line for line in map(json.loads, capsys.readouterr().out.splitlines())}


@pytest.mark.parametrize(("listed", "call", "refused", "fails"), [
    ("rule", "refused: gateway", "refused: HTTP 401", 0),
    # The key sees one tool more than the rule.
    ("more", "refused: gateway", "refused: HTTP 401", 1),
    # The call of a listed tool reaches the server: the key may call.
    ("rule", "reached: ok", "refused: HTTP 401", 1),
    # A random key is taken.
    ("rule", "refused: gateway", "tools: 8", 2),
])
def test_a_list_only_route_passes_only_on_a_list_and_a_refused_call(checks, monkeypatch, capsys, listed, call,
                                                                    refused, fails):
    url = "http://gw/infra-cluster/mcp"
    monkeypatch.setattr(checks, "GATEWAY_CONFIG", str(GATEWAY_CONFIG))
    rule = checks.rule_tools("infra-cluster")
    assert len(rule) == 8
    fake_gateway(checks, monkeypatch, {url: rule if listed == "rule" else sorted(rule + ["pods_exec"])},
                 {url: call}, refused)
    checks.list_only("mcp-gateway", "probe", "infra-cluster", url)
    got = rows(capsys)
    assert got["infra-cluster: probe key: lists the 8 tools of the rule"]["ok"] is (listed == "rule")
    assert got["infra-cluster: probe key: a call (api_resources_list), not the probe's"]["ok"] is (
        call == "refused: gateway")
    assert checks.failures == fails


def test_a_list_only_route_skips_the_probe_rows_with_a_pending_key(checks, monkeypatch, capsys):
    fake_gateway(checks, monkeypatch, {}, {}, "refused: HTTP 401")
    checks.list_only("mcp-gateway", checks.PENDING, "infra-flux", "http://gw/infra-flux/mcp")
    checks.refused_route("mcp-gateway", checks.PENDING, "http://gw/infra-host/mcp")
    got = rows(capsys)
    assert got["infra-flux: probe key"]["got"] == checks.SKIPPED
    assert got["infra-host: probe key"]["got"] == checks.SKIPPED
    assert checks.failures == 0


@pytest.mark.parametrize(("answer", "fails"), [("refused: HTTP 401", 0), ("tools: 3", 1)])
def test_a_refused_route_passes_on_a_401_only(checks, monkeypatch, capsys, answer, fails):
    monkeypatch.setattr(checks, "listed", lambda key, url="": answer)
    checks.refused_route("mcp-gateway", "probe", "http://gw/main-cluster/mcp")
    assert rows(capsys)["main-cluster: probe key: tools/list"]["ok"] is (fails == 0)
    assert checks.failures == fails


def probe_env(path: Path) -> dict:
    cron = next(d for d in yaml.safe_load_all(path.read_text()) if d and d["kind"] == "CronJob")
    (container,) = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    return {e["name"]: e.get("value") for e in container["env"]}


def test_the_probe_of_infra_lists_on_each_route_of_its_key_and_is_refused_on_the_others():
    """Each READ_ROUTES entry is a route of the client infra-probe at its own
    URL, and each REFUSED_ROUTES URL a route where that client has no key.
    The write routes of the code host have no probe key."""
    env = probe_env(INFRA_PROBE)
    config = yaml.safe_load(GATEWAY_CONFIG.read_text())
    clients = {r["name"]: {k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]} for r in config["routes"]}
    probe_routes = {name for name, c in clients.items() if "infra-probe" in c}
    read = [tuple(p.strip().split("=", 1)) for p in env["READ_ROUTES"].split(",")]
    # The Home Assistant route has a check of its own (HASS_ROUTE, below).
    hass = tuple(env["HASS_ROUTE"].split("=", 1))
    assert {r for r, _ in read} | {hass[0]} == probe_routes
    assert hass == ("infra-hass", "http://mcp-gateway.ai.svc.cluster.local:3000/infra-hass/mcp")
    assert "infra-github-read" in probe_routes and not {"infra-github", "infra-github-ask", "infra-github-edit"} & probe_routes
    for route, url in read:
        assert url == f"http://mcp-gateway.ai.svc.cluster.local:3000/{route}/mcp"
    refused = [u.strip() for u in env["REFUSED_ROUTES"].split(",")]
    names = [u.split("/")[-2] for u in refused]
    assert set(names) == {"infra-host", "main-cluster", "coordinator-vault", "household-hass", "finance"}
    for name in names:
        assert name in clients and "infra-probe" not in clients[name]


# The Home Assistant route of infra (infra-hass, effort 0013): the probe key
# lists each tool of the proxy and holds the list to the dump in git, its call
# of system health goes through, and a call of another tool is refused.

HASS_TOOLS = ROOT / "kubernetes/apps/ai/mcp-gateway/tools"


@pytest.mark.parametrize(("change", "health", "other", "fails"), [
    (None, "reached: ok", "refused: gateway", 0),
    # An upgrade of Home Assistant changed the description of a tool.
    ("description", "reached: ok", "refused: gateway", 1),
    # An upgrade of Home Assistant added a tool.
    ("new", "reached: ok", "refused: gateway", 1),
    # The call of system health does not reach Home Assistant.
    (None, "refused: gateway", "refused: gateway", 1),
    # The probe key may call another tool.
    (None, "reached: ok", "reached: ok", 1),
])
def test_the_hass_route_passes_only_on_the_dump_and_its_one_call(checks, monkeypatch, capsys, change, health,
                                                               other, fails):
    url = "http://gw/infra-hass/mcp"
    monkeypatch.setattr(checks, "GATEWAY_CONFIG", str(GATEWAY_CONFIG))
    monkeypatch.setattr(checks, "HASS_ROUTE", f"infra-hass={url}")
    monkeypatch.setattr(checks, "HASS_TOOLS", str(HASS_TOOLS))
    tools = json.loads((HASS_TOOLS / "home-assistant.json").read_text())["tools"]
    if change == "description":
        tools[0]["description"] = tools[0].get("description", "") + " More."
    if change == "new":
        tools.append({"name": "new_domain__new_tool", "description": "New.", "inputSchema": {"type": "object"}})
    monkeypatch.setattr(checks, "listed", lambda key, url="": "refused: HTTP 401")
    monkeypatch.setattr(checks, "mcp_request",
                        lambda key, method, params, extra=None, url="": (200, {"result": {"tools": tools}}))
    monkeypatch.setattr(checks, "called", lambda key, name, arguments, extra=None, url="":
                        health if name == "system_health__get_system_info" else other)
    checks.hass("mcp-gateway", "probe")
    got = rows(capsys)
    assert got["infra-hass: probe key: lists the 73 tools of the dump"]["ok"] is (change is None)
    assert got["infra-hass: no key: tools/list"]["ok"] is True
    assert checks.failures == fails


HOUSEHOLD_PROBE = ROOT / "kubernetes/apps/ai/agents/household/checks/app/mcp-gateway-probe.yaml"


def test_the_probe_of_the_household_opens_its_browser_route_and_is_refused_on_the_others():
    """BROWSER_ROUTE is a route of the client household-probe at its own URL;
    the other vault and each REFUSED_ROUTES URL are routes where that client
    has no key. The vault route of the coordinator joins with its server."""
    env = probe_env(HOUSEHOLD_PROBE)
    config = yaml.safe_load(GATEWAY_CONFIG.read_text())
    clients = {r["name"]: {k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]} for r in config["routes"]}
    probe_routes = {name for name, c in clients.items() if "household-probe" in c}
    assert probe_routes - {"coordinator-vault", "household-hass", "household-hamcp"} == {env["BROWSER_ROUTE"]} == {"household-browser"}
    # The Home Assistant route has a check of its own (HASS_HOUSEHOLD_ROUTE,
    # below).
    assert tuple(env["HASS_HOUSEHOLD_ROUTE"].split("=", 1)) == (
        "household-hass", "http://mcp-gateway.ai.svc.cluster.local:3000/household-hass/mcp")
    assert "hass-proxy.agents-household.svc.cluster.local:3000" in env["GATEWAY_ONLY_SERVERS"].split(",")
    assert tuple(env["HAMCP_HOUSEHOLD_ROUTE"].split("=", 1)) == (
        "household-hamcp", "http://mcp-gateway.ai.svc.cluster.local:3000/household-hamcp/mcp")
    assert "ha-mcp.agents-household.svc.cluster.local:8086" in env["GATEWAY_ONLY_SERVERS"].split(",")
    assert env["BROWSER_GATEWAY_URL"] == "http://mcp-gateway.ai.svc.cluster.local:3000/household-browser/mcp"
    refused = [u.strip() for u in env["REFUSED_ROUTES"].split(",")] + [env["OTHER_VAULT_GATEWAY_URL"]]
    names = [u.split("/")[-2] for u in refused]
    assert set(names) == {"finance", "main-vault", "main-browser", "main-host", "finance-vault"} | INFRA_ROUTES
    for name in names:
        assert name in clients and "household-probe" not in clients[name]
    assert env["TRUST_DOMAIN_NAMESPACES"] == "agents-household"


# The Home Assistant route of the household (household-hass, effort 0013):
# the probe key lists the tools of the rule and calls the date and time, the
# guardrails refuse their test calls, the writes that need a person are
# refused at the gateway, and no entity of a sensitive domain is exposed.

LIVE_CONTEXT = ("Live Context: An overview of the areas and the devices in this smart home:\n"
                "- names: A\n  domain: light\n  state: 'on'\n- names: B\n  domain: light\n"
                "  state: 'off'\n- names: C\n  domain: media_player\n  state: idle\n")


@pytest.mark.parametrize(("fault", "fails"), [
    (None, 0),
    # A cover is exposed to Assist.
    ("cover", 1),
    # G-A is gone: Home Assistant answers the test call with its own error.
    ("G-A", 1),
    # A write that needs a person is on the route.
    ("ask", 1),
    # The live context changed its form: no entity is found.
    ("empty", 1),
])
def test_the_household_hass_route_passes_only_with_its_guards_and_no_sensitive_entity(checks, monkeypatch, capsys,
                                                                                      fault, fails):
    url = "http://gw/household-hass/mcp"
    monkeypatch.setattr(checks, "GATEWAY_CONFIG", str(GATEWAY_CONFIG))
    monkeypatch.setattr(checks, "HASS_HOUSEHOLD_ROUTE", f"household-hass={url}")
    want = checks.rule_tools("household-hass")
    assert len(want) == 62
    monkeypatch.setattr(checks, "listed", lambda key, url="": "refused: HTTP 401")
    monkeypatch.setattr(checks, "listed_names", lambda key, url="": want)
    live = LIVE_CONTEXT + ("- names: D\n  domain: cover\n" if fault == "cover" else "")

    def answer(text, error=False):
        return 200, {"result": {"isError": error, "content": [{"type": "text", "text": text}]}}

    def request(key, method, params, extra=None, url=""):
        name, arguments = params["name"], params["arguments"]
        if name in checks.HASS_HOUSEHOLD_REFUSED and not (fault == "ask" and name == "config__configure_flow"):
            return 400, {"error": {"message": "unknown resource"}}
        if name == "homeassistant__GetLiveContext":
            return answer("{}" if fault == "empty" else live)
        if name == "config__update_entity_settings" and "new_entity_id" in arguments and fault == "G-A":
            return answer("Entity not found", error=True)
        if name in ("config__update_entity_settings", "config__start_flow"):
            return answer("household-hass: refused", error=True)
        return answer("{}")

    monkeypatch.setattr(checks, "mcp_request", request)
    checks.hass_household("mcp-gateway", "probe")
    got = rows(capsys)
    assert got["household-hass: probe key: lists the 62 tools of the rule"]["ok"] is True
    assert got["household-hass: exposure by domain"]["ok"] is (fault not in ("cover", "empty"))
    assert "names" not in json.dumps(got) and "'on'" not in json.dumps(got)
    assert checks.failures == fails


# The routes of infra in the gateway config, and the clients of the infra
# domain: the agent, its probe and the host approval plugin.
INFRA_ROUTES = {r["name"] for r in yaml.safe_load(GATEWAY_CONFIG.read_text())["routes"]
                if r["name"].startswith("infra-")}
INFRA_CLIENTS = {"infra", "infra-probe", "infra-host"}
OTHER_PROBES = {
    "finance-probe": ROOT / "kubernetes/apps/ai/agents/finance/checks/app/mcp-gateway-probe.yaml",
    "household-probe": HOUSEHOLD_PROBE,
    "main-probe": ROOT / "kubernetes/apps/ai/agents/main/checks/app/mcp-gateway-probe.yaml",
}


@pytest.mark.parametrize("client", sorted(OTHER_PROBES))
def test_the_probe_of_each_other_domain_is_refused_on_each_route_of_infra(client):
    """The probe key of each other trust domain tries each infra-* route
    of the config and must get a 401: the live half of "each infra route
    refuses each other key". It holds a probe key only, never a key of an
    agent; the static half is the test below."""
    env = probe_env(OTHER_PROBES[client])
    config = yaml.safe_load(GATEWAY_CONFIG.read_text())
    clients = {r["name"]: {k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]} for r in config["routes"]}
    assert client not in INFRA_CLIENTS and any(client in c for c in clients.values())
    refused = {u.strip().split("/")[-2] for u in env["REFUSED_ROUTES"].split(",")}
    assert INFRA_ROUTES <= refused
    for name in INFRA_ROUTES:
        assert client not in clients[name], name
    assert {"infra-cluster", "infra-flux", "infra-cluster-site2", "infra-flux-site2", "infra-terraform",
            "infra-github", "infra-github-edit", "infra-host"} <= INFRA_ROUTES


def key_hashes(config: dict) -> dict[str, set[str]]:
    """Each key hash of the config, with the clients that it opens."""
    found: dict[str, set[str]] = {}
    for r in config["routes"]:
        for k in r["policies"]["apiKey"]["keys"]:
            found.setdefault(k["keyHash"], set()).add(k["metadata"]["client"])
    return found


def infra_routes_take_infra_keys_only(config: dict) -> None:
    """The gateway takes a key on a route only when the route lists its
    hash (apiKey mode strict). So a key of another client, the agent keys
    too, is refused on each infra-* route when no such route lists its
    hash, and when no hash of infra is the hash of another client."""
    owners = key_hashes(config)
    for r in config["routes"]:
        if not r["name"].startswith("infra-"):
            continue
        assert r["policies"]["apiKey"]["mode"] == "strict", r["name"]
        for k in r["policies"]["apiKey"]["keys"]:
            assert k["metadata"]["client"] in INFRA_CLIENTS, (r["name"], k["metadata"]["client"])
            assert owners[k["keyHash"]] <= INFRA_CLIENTS, (r["name"], owners[k["keyHash"]])


def test_each_route_of_infra_takes_the_keys_of_infra_only():
    infra_routes_take_infra_keys_only(yaml.safe_load(GATEWAY_CONFIG.read_text()))


@pytest.mark.parametrize("plant", ["client", "hash", "mode"])
def test_a_planted_key_of_another_client_on_a_route_of_infra_fails(plant):
    config = yaml.safe_load(GATEWAY_CONFIG.read_text())
    other = next(k for r in config["routes"] if r["name"] == "household-browser"
                 for k in r["policies"]["apiKey"]["keys"] if k["metadata"]["client"] == "coordinator")
    route = next(r for r in config["routes"] if r["name"] == "infra-flux")
    keys = route["policies"]["apiKey"]["keys"]
    if plant == "client":
        keys.append(dict(other))
    elif plant == "hash":
        keys.append({"keyHash": other["keyHash"], "metadata": {"client": "infra", "route": "infra-flux"}})
    else:
        route["policies"]["apiKey"]["mode"] = "optional"
    with pytest.raises(AssertionError):
        infra_routes_take_infra_keys_only(config)
