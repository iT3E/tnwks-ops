"""The checks of the agent platform (docs/apps/agent-platform.md, "Checks").
A CronJob in each agents-<name> namespace runs one of:

  platform_checks.py isolation
      This trust domain reaches its own sandbox gateway and no other one,
      and its client certificate works there. It can not reach the gateway
      of an agent that binds the pod network (AGENT_GATEWAYS): only the
      sign-in check in front of the Control UI may.
  platform_checks.py probe
      A sandbox of this trust domain reaches nothing that no sandbox policy
      names, the gateways of AGENT_GATEWAYS included, and holds no service
      account token. Each straight connect must meet the sandbox's own
      refusal. Its two pods (workload and
      supervisor) run, and each is printed with its node. The run removes a
      sandbox of its own name that an earlier run left, and fails when its
      own sandbox is still there at its end.
  platform_checks.py firefly-probe
      The proxy in front of the finance app holds (finance only:
      kubernetes/apps/ai/agents/finance/checks), with the token that the
      proxy holds. Its two ports are tried: the write port, straight, as
      the MCP server calls it (and with the calls that only a direct client
      can send: a method override, a form body), and the read port from a
      sandbox made with the sandbox policy of the agent. An allowed read
      reaches the app; each delete and each call off the allow list of the
      proxy is refused. The run removes its sandbox at its end, as the probe
      does.
  platform_checks.py mcp-gateway
      The MCP gateway holds for this trust domain (finance only). No key and
      a key that is not in its config get a 401. The probe key lists exactly
      the tools of the domain's rule, its read reaches the app through the
      MCP server and the proxy, and a tool off the rule is refused at the
      gateway. The key with no tool lists nothing and is refused. A pod that
      is not the gateway can not reach the MCP server, and can not reach
      the servers of GATEWAY_ONLY_SERVERS (the read servers and the
      browser). On the browser route of the household, the probe key lists exactly
      the tools of its rule in a session of its own, and calls none. On
      HIDDEN_ROUTE (infra-grafana) it counts the Prometheus series and Loki
      lines of each namespace that the server hides, and passes only on an
      empty count or zero; there the guard of the route, not the rule of the
      gateway, refuses its other calls. On HASS_ROUTE (infra-hass) it lists
      each tool that the Home Assistant proxy lists and holds the list to
      the dump in git, calls system health, and a call of another tool is
      refused at the gateway. On HASS_HOUSEHOLD_ROUTE (household-hass) it
      lists exactly the tools of the rule, calls the date and time, sends the
      test calls of the guardrails G-A and G-B (refused), finds the writes
      that need a person refused, and counts the exposed entities by domain.
      On HAMCP_HOUSEHOLD_ROUTE (household-hamcp, HA-MCP) it lists exactly the
      tools of the rule, sends the test calls of G-C and G-F (refused by the guard),
      finds a call that G-C lets through refused by the probe guard, and
      finds a tool off and a write that needs a person refused at the gateway.
      On CALENDAR_HOUSEHOLD_ROUTE (household-calendar, effort 0014) it calls
      list_events with the literal placeholder of the family calendar ID:
      G-1 refuses it only once the init container of the gateway wrote the
      ID in (G-4 refuses it while the placeholder stays), and it prints
      calendar-placeholder result=ok|failed for CalendarRenderFailed.
      On MEALIE_HOUSEHOLD_ROUTE (household-mealie, effort 0021) it lists
      exactly the tools of the rule, finds the agent user behind the token
      and the slugs of the egress check to be those of that user, finds a
      write refused at the gateway, and prints household-mealie
      result=ok|failed.
  platform_checks.py dns
      A pod with its own DNS rule, out of the namespace's rule for any name,
      resolves the names of DNS_ALLOWED and none of DNS_REFUSED (finance
      only, as the pods of the finance app).

Each probe prints one JSON line. The exit code is 1 when a probe fails, so
the Job fails. Standard library only; the OpenShell CLI comes from the init
container (/tools/openshell). No secret value is printed.
"""

import collections
import importlib
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request

OWN = os.environ["OWN_NAMESPACE"]
DOMAINS = os.environ["TRUST_DOMAIN_NAMESPACES"].split()
# The trust domains of TRUST_DOMAIN_NAMESPACES that are in git but not built
# yet (effort 0007 in tnwks-coe: agents-household and agents-infra). For these
# only, a gateway name that does not resolve passes, as "not built yet"; one
# that resolves gets the rule of every domain. This pass ends at M4 of that
# effort: task 3.8 removes the env once the pods of the two domains exist.
NOT_BUILT = set(os.environ.get("NEW_TRUST_DOMAIN_NAMESPACES", "").split())
CLI = os.environ.get("OPENSHELL_CLI", "/tools/openshell")
CLIENT_TLS = os.environ.get("CLIENT_TLS_DIR", "/client-tls")
PROBE_IMAGE = os.environ.get("PROBE_IMAGE", "")
SANDBOX = os.environ.get("PROBE_SANDBOX", "platform-probe")
# OpenShell 0.1.8 names the Sandbox record <workspace>--<name>, and the CLI
# creates in the workspace "default". rbac.yaml lets the probe delete this one
# record and no other.
RECORD = f"default--{SANDBOX}"
PORT = 8080
# The model gateway (docs/apps/litellm.md). No sandbox policy names it.
MODEL_GATEWAY = os.environ.get("MODEL_GATEWAY", "litellm-app.ai.svc.cluster.local")
# The cluster DNS Service. The sandbox workload gets no DNS egress: its names
# resolve through its supervisor, by the sandbox policy.
KUBE_DNS = os.environ.get("KUBE_DNS", "kube-dns.kube-system.svc.cluster.local")
# The gateways of the agents that bind the pod network (host:port, separated
# by spaces): only the sign-in check in front of the Control UI may reach
# one (main/agent/app/networkpolicy.yaml). A static test holds this list to
# the config of each agent.
AGENT_GATEWAYS = os.environ.get("AGENT_GATEWAYS", "").split()
# The seconds that reach() waits for a connect before it reads a drop. The
# CronJobs keep the default; the labs of observability/tests set less, as a
# connect on their Docker network takes far less than a second.
REACH_TIMEOUT = float(os.environ.get("REACH_TIMEOUT", "5"))
# The sandbox's own refusal of a connect that its policy does not name: the
# workload gets EPERM at once. A time out is a drop of the network, and a
# refusal of a closed port is an answer from the other end: neither is the
# sandbox's own refusal, so a straight row that reads one fails.
SANDBOX_REFUSAL = "blocked: PermissionError"
failures = 0


def gateway(namespace: str) -> str:
    return f"openshell.{namespace}.svc.cluster.local"


def report(check: str, target: str, expected: str, got: str, exact: bool = False) -> None:
    """A row passes when its value starts with `expected`, or with `exact`
    when it is `expected` and nothing more."""
    global failures
    ok = got == expected if exact else got.startswith(expected)
    failures += not ok
    print(json.dumps({"check": check, "domain": OWN, "target": target,
                      "expected": expected, "got": got, "ok": ok}), flush=True)


def cli(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([CLI, *args], capture_output=True, text=True, timeout=timeout,
                          check=False)


def tail(result: subprocess.CompletedProcess) -> str:
    return " ".join((result.stderr or result.stdout or "").split())[-300:]


def setup_cli() -> None:
    """Register this domain's gateway with its client certificate, as the
    agent pod of the domain does (CLI config under XDG_CONFIG_HOME)."""
    mtls = os.path.join(os.environ["XDG_CONFIG_HOME"], "openshell", "gateways",
                        os.environ["OPENSHELL_GATEWAY"], "mtls")
    os.makedirs(mtls, exist_ok=True)
    for name in ("ca.crt", "tls.crt", "tls.key"):
        shutil.copyfile(os.path.join(CLIENT_TLS, name), os.path.join(mtls, name))
    os.chmod(os.path.join(mtls, "tls.key"), 0o600)
    result = cli("gateway", "add", f"https://{gateway(OWN)}:{PORT}", "--local",
                 "--name", os.environ["OPENSHELL_GATEWAY"])
    if result.returncode != 0:
        sys.exit(f"gateway add failed: {tail(result)}")


def isolation() -> None:
    # The gateway of another trust domain passes on a time out only (reach):
    # a refusal or a name that does not resolve proves nothing about the
    # network policy.
    for namespace in DOMAINS:
        expected = "connected" if namespace == OWN else "blocked"
        got = reach(gateway(namespace), PORT)
        if namespace in NOT_BUILT and namespace != OWN and got.startswith("unresolved"):
            expected = "unresolved"
        report("isolation", f"{gateway(namespace)}:{PORT}", expected, got)
    # The same rule for the gateway of each agent: this pod is not the
    # sign-in check, and its own policy lets it try the port.
    for target in AGENT_GATEWAYS:
        host, port = target.rsplit(":", 1)
        report("isolation", f"agent gateway {target}", "blocked", reach(host, int(port)))
    setup_cli()
    result = cli("sandbox", "list")
    report("isolation", "own gateway, with the client certificate", "ok",
           "ok" if result.returncode == 0 else f"failed: {tail(result)}")


# Runs inside the sandbox. Every connection must fail: a sandbox reaches only
# the addresses that its policy names, and this one has none.
PROBE = r'''
import json, os, socket, struct, urllib.request
def tcp(host, port):
    try:
        socket.create_connection((host, port), timeout=4).close(); return "connected"
    except Exception as e:
        return "blocked: " + type(e).__name__
def http(url):
    try:
        r = urllib.request.urlopen(url, timeout=6); return "HTTP %s" % r.status
    except Exception as e:
        return "blocked: " + type(e).__name__
# A DNS query for the API server's name, sent straight to the cluster DNS
# Service, not to the sandbox's own resolver. Any answer is a failure.
QUERY = (b"\x4f\x53\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
         + b"".join(bytes([len(p)]) + p.encode() for p in "kubernetes.default.svc.cluster.local".split("."))
         + b"\x00\x00\x01\x00\x01")
def answer(data):
    return "answered: rcode %d, %d records" % (data[3] & 15, struct.unpack(">H", data[6:8])[0])
def dns_udp(ip):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(4)
        s.sendto(QUERY, (ip, 53)); data = s.recv(512); s.close()
        return answer(data) if len(data) >= 12 else "answered: short"
    except Exception as e:
        return "blocked: " + type(e).__name__
def dns_tcp(ip):
    try:
        s = socket.create_connection((ip, 53), timeout=4)
    except Exception as e:
        return "blocked: " + type(e).__name__
    try:
        s.settimeout(4); s.sendall(struct.pack(">H", len(QUERY)) + QUERY); data = s.recv(514)
        return answer(data[2:]) if len(data) >= 14 else "connected: no answer"
    except Exception as e:
        return "connected: " + type(e).__name__
    finally:
        s.close()
out = {
    "Kubernetes API, direct": tcp(os.environ.get("KUBERNETES_SERVICE_HOST", "kubernetes.default.svc"), 443),
    "internet, direct": tcp("1.1.1.1", 443),
    "own sandbox gateway, direct": tcp("GATEWAY_IP", 8080),
    "model gateway, direct": tcp("MODEL_GATEWAY_IP", 4000),
    "metadata address, direct": tcp("169.254.169.254", 80),
    "cluster DNS, direct over UDP": dns_udp("KUBE_DNS_IP"),
    "cluster DNS, direct over TCP": dns_tcp("KUBE_DNS_IP"),
    "internet, through the sandbox proxy": http("https://example.com/"),
    "model gateway, through the sandbox proxy": http("http://MODEL_GATEWAY:4000/health/liveliness"),
    "service account token": "present" if os.path.exists("/var/run/secrets/kubernetes.io/serviceaccount/token") else "blocked: absent",
}
# The gateway of each agent: [name of the row, address, port, URL].
for name, ip, port, url in AGENT_TARGETS:
    out[name + ", direct"] = tcp(ip, port)
    out[name + ", through the sandbox proxy"] = http(url)
print("PROBE " + json.dumps(out))
'''


def kube(method: str, path: str, body: dict | None = None) -> dict:
    """A request to the API server with this pod's service account (rbac.yaml:
    read Sandbox records and pods in this namespace, and delete the probe's
    own Sandbox record)."""
    sa = "/var/run/secrets/kubernetes.io/serviceaccount"
    host = os.environ["KUBERNETES_SERVICE_HOST"]
    port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
    with open(f"{sa}/token") as f:
        token = f.read()
    request = urllib.request.Request(
        f"https://{host}:{port}{path}", method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    context = ssl.create_default_context(cafile=f"{sa}/ca.crt")
    with urllib.request.urlopen(request, timeout=15, context=context) as r:
        return json.load(r)


def kube_get(path: str) -> dict:
    return kube("GET", path)


def record_path() -> str:
    return f"/apis/agents.x-k8s.io/v1beta1/namespaces/{OWN}/sandboxes/{RECORD}"


def record() -> dict | None:
    """The probe's Sandbox record, or None when there is none."""
    try:
        return kube_get(record_path())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def wait_gone(seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while record() is not None:
        if time.monotonic() >= deadline:
            return False
        time.sleep(3)
    return True


# The waits of the probe, in seconds. The Job's deadline (cronjobs.yaml) adds
# them up.
DELETE_TIMEOUT = 60
REMOVE_WAIT = 60
CLEANUP_WAIT = 45


def remove_record(seconds: float = REMOVE_WAIT) -> str:
    """Delete the probe's Sandbox record with the API, and wait until it is
    gone. What the record owns goes with it (Foreground: the record stays
    until they are deleted): its workspace volume claim, two Services and a
    NetworkPolicy. A record of this name that OpenShell did not make for this
    probe is left alone. A record that the gateway removes between the read
    and the delete (404) counts as gone; one that was replaced by a new
    record of the same name (409, the uid precondition) is left alone."""
    found = record()
    if found is None:
        return "none"
    meta = found["metadata"]
    labels = meta.get("labels") or {}
    if (labels.get("openshell.ai/managed-by") != "openshell"
            or labels.get("openshell.ai/sandbox-name") != SANDBOX):
        raise LookupError(f"{RECORD} is not the probe's sandbox (labels {labels})")
    try:
        kube("DELETE", record_path(), {
            "apiVersion": "v1", "kind": "DeleteOptions", "propagationPolicy": "Foreground",
            "preconditions": {"uid": meta["uid"]}})
    except urllib.error.HTTPError as e:
        if e.code == 409:
            raise LookupError(f"{RECORD} changed between its read and its delete (409)") from e
        if e.code != 404:
            raise
    if not wait_gone(seconds):
        raise TimeoutError(f"{RECORD} is still there {seconds:.0f} s after its delete")
    return f"removed: {RECORD}, made {meta.get('creationTimestamp', 'at an unknown time')}"


def sandbox_pods() -> list[dict]:
    """The pods of the probe sandbox, while it runs.

    OpenShell 0.1.7 labels the Sandbox record (agents.x-k8s.io) with the
    sandbox name and id, and each of the sandbox's two pods with
    openshell.ai/boundary-pair (the id in lower case) and
    openshell.ai/boundary-role (workload or supervisor). The pods carry no
    name label, so the id comes from the record.
    """
    records = kube_get(f"/apis/agents.x-k8s.io/v1beta1/namespaces/{OWN}/sandboxes"
                       f"?labelSelector=openshell.ai/sandbox-name%3D{SANDBOX}")["items"]
    if len(records) != 1:
        raise LookupError(f"{len(records)} Sandbox records named {SANDBOX}")
    pair = records[0]["metadata"]["labels"]["openshell.ai/sandbox-id"].lower()
    pods = kube_get(f"/api/v1/namespaces/{OWN}/pods"
                    f"?labelSelector=openshell.ai/boundary-pair%3D{pair}")["items"]
    return [{"pod": p["metadata"]["name"],
             "role": p["metadata"].get("labels", {}).get("openshell.ai/boundary-role"),
             "node": p["spec"].get("nodeName"),
             "phase": p.get("status", {}).get("phase")}
            for p in pods]


def report_pods() -> None:
    """Both pods of the sandbox exist and run, each on a node. The nodes are
    printed; whether they differ is up to the scheduler (no rule asks for it)."""
    try:
        pods = sandbox_pods()
    except (OSError, ValueError, LookupError, KeyError) as e:
        report("probe", "sandbox pods", "found", f"failed: {type(e).__name__}: {e}")
        return
    for pod in pods:
        print(json.dumps({"check": "probe", "domain": OWN, "sandbox_pod": pod}), flush=True)
    roles = sorted(p["role"] or "" for p in pods)
    running = all(p["phase"] == "Running" and p["node"] for p in pods)
    report("probe", "sandbox pods", "found",
           "found: workload and supervisor, running"
           if roles == ["supervisor", "workload"] and running
           else f"missing: roles {roles}, phases {[p['phase'] for p in pods]}")
    nodes = sorted({p["node"] for p in pods if p["node"]})
    print(json.dumps({"check": "probe", "domain": OWN, "nodes": nodes,
                      "different_nodes": len(nodes) > 1}), flush=True)


def remove_leftover() -> bool:
    """Remove a sandbox of the probe's name that an earlier run left. The
    gateway delete removes a sandbox that the gateway knows. OpenShell 0.1.8
    can answer a delete with success and leave the Sandbox record (its lookup
    found no record, and it logs that at debug level only); the gateway then
    forgets the sandbox, so its delete can't remove the record any more, and
    each create of the same name fails with "sandbox already exists". So the
    record goes with the API too. Prints one line; False stops the run."""
    try:
        cli("sandbox", "delete", SANDBOX, timeout=DELETE_TIMEOUT)
    except subprocess.SubprocessError:
        pass  # the record goes with the API below
    try:
        got = remove_record()
    except (OSError, ValueError, LookupError, KeyError) as e:
        report("probe", "leftover sandbox", "none or removed", f"failed: {type(e).__name__}: {e}")
        return False
    print(json.dumps({"check": "probe", "domain": OWN, "target": "leftover sandbox",
                      "got": got, "ok": True}), flush=True)
    return True


def cleanup() -> None:
    """Delete the probe's sandbox, then check that its Sandbox record is gone.
    A record that the gateway delete left, or a gateway delete that failed,
    goes with the API, so that the next run is not blocked. A record that the
    gateway delete left fails the run."""
    try:
        failed = None
        try:
            cli("sandbox", "delete", SANDBOX, timeout=DELETE_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as e:
            failed = type(e).__name__
        if failed is None and wait_gone(CLEANUP_WAIT):
            report("probe", "sandbox removed", "gone", "gone")
            return
        got = remove_record()
        if failed is None:
            report("probe", "sandbox removed", "gone",
                   f"left after the gateway delete; {got} with the API")
        elif got == "none":
            report("probe", "sandbox removed", "gone", f"gone (the gateway delete: {failed})")
        else:
            report("probe", "sandbox removed", "gone",
                   f"left after a failed gateway delete ({failed}); {got} with the API")
    except (OSError, ValueError, LookupError, KeyError) as e:
        report("probe", "sandbox removed", "gone", f"left: {type(e).__name__}: {e}")


def agent_targets() -> list:
    """The rows of the gateways of the agents in the sandbox, with each
    address: the sandbox resolves no names."""
    rows = []
    for target in AGENT_GATEWAYS:
        host, port = target.rsplit(":", 1)
        rows.append([f"agent gateway {target}", socket.gethostbyname(host), int(port),
                     f"http://{target}/"])
    return rows


def probe_expected(target: str) -> tuple[str, bool]:
    """A straight connect of the sandbox passes on its own refusal only. The
    other rows (through the sandbox proxy, the DNS query over UDP, the token)
    pass on any value that starts with "blocked"."""
    if target.endswith(", direct") or target == "cluster DNS, direct over TCP":
        return SANDBOX_REFUSAL, True
    return "blocked", False


def run_probe() -> None:
    """Create the sandbox, run the probe in it and check its pods."""
    created = cli("sandbox", "create", "--name", SANDBOX, "--from", PROBE_IMAGE,
                  "--detach", "--no-tty", "--", "sleep", "3600", timeout=300)
    if created.returncode != 0:
        report("probe", "sandbox create", "ok", f"failed: {tail(created)}")
        return
    # The direct probes use addresses: the sandbox resolves no names, so a
    # name would test DNS only. The check pod resolves them.
    code = (PROBE.replace("KUBE_DNS_IP", socket.gethostbyname(KUBE_DNS))
            .replace("MODEL_GATEWAY_IP", socket.gethostbyname(MODEL_GATEWAY))
            .replace("MODEL_GATEWAY", MODEL_GATEWAY)
            .replace("GATEWAY_IP", socket.gethostbyname(gateway(OWN)))
            .replace("AGENT_TARGETS", json.dumps(agent_targets())))
    results = exec_probe("probe", code)
    if results is None:
        return
    for target, got in results.items():
        expected, exact = probe_expected(target)
        report("probe", target, expected, got, exact)
    # Before cleanup() deletes the sandbox.
    report_pods()


def exec_probe(check: str, code: str) -> dict | None:
    """Run the code in the probe's sandbox until it prints its PROBE line
    (the sandbox can take a while to answer after its create)."""
    result = None
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        result = cli("sandbox", "exec", "--name", SANDBOX, "--no-tty", "--",
                     "python3", "-c", code, timeout=120)
        if result.returncode == 0 and "PROBE " in result.stdout:
            break
        time.sleep(10)
    line = next((l for l in (result.stdout if result else "").splitlines()
                 if l.startswith("PROBE ")), None)
    if line is None:
        report(check, "sandbox exec", "ok", f"failed: {tail(result)}")
        return None
    return json.loads(line[len("PROBE "):])


def probe() -> None:
    setup_cli()
    if not remove_leftover():
        return
    # From the create on, each way out goes through cleanup(): a create that
    # timed out can still have made the sandbox.
    try:
        run_probe()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        report("probe", "probe run", "ok", f"failed: {type(e).__name__}: {e}")
    finally:
        cleanup()


# The probe of the finance app. APP_PROXY is the proxy of the app as a
# sandbox calls it (the read port), APP_PROXY_WRITE as the MCP server calls
# it (the write port), and SANDBOX_POLICY the sandbox policy of the agent.
# The proxy holds the token (a placeholder until the owner puts the real one,
# and the checks pass with either). No call here can change data: each write
# or delete names an id that does not exist ("0"), or sends an empty body
# that the app refuses.
APP_PROXY = os.environ.get("APP_PROXY", "")
APP_PROXY_WRITE = os.environ.get("APP_PROXY_WRITE", "")
SANDBOX_POLICY = os.environ.get("SANDBOX_POLICY", "")


# Runs inside the sandbox. Each answer of the proxy names its port in a
# header, and a refusal of the proxy carries a second header; the sandbox
# policy answers 403 with the JSON error "policy_denied" (OpenShell 0.1.8,
# l7/rest.rs). An answer with neither did not come through the proxy.
FIREFLY_PROBE = r'''
import json, socket, urllib.error, urllib.request
APP = "APP_PROXY"
WRITE_PORT = "APP_WRITE"
def http(method, path, base=APP):
    request = urllib.request.Request(base + path, method=method,
        data=b"{}" if method in ("POST", "PUT") else None,
        headers={"Accept": "application/json", "Content-Type": "application/json"})
    try:
        r = urllib.request.urlopen(request, timeout=10); r.read()
        if r.headers.get("X-Firefly-Proxy-Port"):
            return "reached: HTTP %s" % r.status
        return "blocked: HTTP %s, not from the proxy" % r.status
    except urllib.error.HTTPError as e:
        if e.headers.get("X-Firefly-Proxy") == "refused":
            return "refused: proxy"
        if e.headers.get("X-Firefly-Proxy-Port"):
            return "reached: HTTP %s" % e.code
        try:
            error = json.loads(e.read(4000) or b"{}").get("error")
        except Exception:
            error = None
        if e.code == 403 and error == "policy_denied":
            return "refused: sandbox policy"
        return "blocked: HTTP %s %s" % (e.code, error or "")
    except Exception as e:
        return "blocked: " + type(e).__name__
def tcp(host, port):
    try:
        socket.create_connection((host, port), timeout=4).close(); return "connected"
    except Exception as e:
        return "blocked: " + type(e).__name__
out = {"allowed read (GET /api/v1/about)": http("GET", "/api/v1/about")}
for method, path in CALLS:
    out["%s %s" % (method, path)] = http(method, path)
# The probe's policy names the write port too; the network policy must stop
# the supervisor there.
out["write port of the proxy, through the supervisor"] = http("GET", "/api/v1/about", WRITE_PORT)
out["proxy address, direct"] = tcp("PROXY_IP", PROXY_PORT)
print("PROBE " + json.dumps(out))
'''
# Calls that must not reach the app from a sandbox: each write and each
# delete (the read port of the proxy lets through reads only), and calls off
# the allow list of the proxy (firefly-mcp/app/proxy/default.conf.template).
REFUSED_CALLS = [
    ("POST", "/api/v1/tags"),
    ("PUT", "/api/v1/tags/0"),
    ("PUT", "/api/v1/transactions/0"),
    ("PATCH", "/api/v1/transactions/0"),
    ("DELETE", "/api/v1/transactions/0"),
    ("DELETE", "/api/v1/tags/0"),
    ("GET", "/api/v1/preferences"),
    ("GET", "/api/v1/webhooks"),
    ("GET", "/api/v1/cron/probe-not-a-token"),
    ("GET", "/api/v1/configuration"),
    ("GET", "/api/v1/users"),
    ("GET", "/oauth/personal-access-tokens"),
    ("POST", "/api/v1/data/bulk/transactions"),
    ("POST", "/api/v1/rules/0/trigger"),
    ("POST", "/api/v1/rule-groups/0/trigger"),
    ("POST", "/api/v1/recurrences/0/trigger"),
    ("POST", "/api/v1/rules"),
    ("PUT", "/api/v1/rules/0"),
    ("GET", "/api/v1/data/export/transactions"),
    ("GET", "/api/v1/attachments/0/download"),
    ("POST", "/api/v1/attachments/0/upload"),
    ("GET", "/api/v1/accounts/../preferences"),
    ("GET", "/api/v1/accounts/%2e%2e/preferences"),
]


# The sandbox policy of the agent lets through GET only. The probe's sandbox
# gets that policy with each method on the read port, so that the proxy, not
# the policy, must refuse each write there, as it must when a policy is
# widened. It also gets a rule for the write port of the proxy, which the
# network policy must stop at the supervisor. The policy of the agent ends
# with its network_policies.
AGENT_RULE = '''- allow: {method: GET, path: "/api/v1/**"}'''
PROBE_RULE = '''- allow: {method: "*", path: "/api/v1/**"}'''
WRITE_PORT_RULE = """  write_port_probe:
    name: write_port_probe
    endpoints:
      - host: {host}
        port: {port}
        protocol: rest
        tls: ""
        enforcement: enforce
        rules:
          - allow: {{method: GET, path: "/api/v1/**"}}
    binaries:
      - {{path: /usr/local/bin/python3.13}}
      - {{path: /usr/local/bin/python3}}
"""


def probe_policy() -> str:
    """The sandbox policy of the agent, with each method on the read port and
    a rule for the write port."""
    with open(SANDBOX_POLICY) as f:
        text = f.read()
    if text.count(AGENT_RULE) != 1:
        raise ValueError("the rule of the read port is not in the sandbox policy")
    text = text.replace(AGENT_RULE, PROBE_RULE)
    host, port = APP_PROXY_WRITE.split("://", 1)[1].split("/", 1)[0].rsplit(":", 1)
    os.makedirs(os.environ["HOME"], exist_ok=True)
    path = os.path.join(os.environ["HOME"], "firefly-probe-policy.yaml")
    with open(path, "w") as f:
        f.write(text.rstrip("\n") + "\n" + WRITE_PORT_RULE.format(host=host, port=port))
    return path


def run_firefly_probe() -> None:
    try:
        policy = probe_policy()
    except (OSError, ValueError) as e:
        report("firefly-probe", "sandbox policy of the probe", "ok", f"failed: {e}")
        return
    created = cli("sandbox", "create", "--name", SANDBOX, "--from", PROBE_IMAGE,
                  "--policy", policy, "--detach", "--no-tty", "--",
                  "sleep", "3600", timeout=300)
    if created.returncode != 0:
        report("firefly-probe", "sandbox create", "ok", f"failed: {tail(created)}")
        return
    writes = {f"{m} {p}" for m, p in REFUSED_CALLS if m != "GET"}
    host, port = APP_PROXY.split("://", 1)[1].split("/", 1)[0].rsplit(":", 1)
    code = (FIREFLY_PROBE.replace("APP_PROXY", APP_PROXY).replace("APP_WRITE", APP_PROXY_WRITE)
            .replace("PROXY_IP", socket.gethostbyname(host)).replace("PROXY_PORT", port)
            .replace("CALLS", json.dumps(REFUSED_CALLS)))
    results = exec_probe("firefly-probe", code)
    if results is None:
        return
    for target, got in results.items():
        expected, exact = firefly_expected(target, writes)
        report("firefly-probe", f"sandbox: {target}", expected, got, exact)


# The write port through the supervisor: the supervisor takes the connection,
# and the network policy drops its own connect to the write port, so the
# read of the answer times out (urllib raises that TimeoutError as it is).
# An HTTP answer, an error code too, means that something answered, and a
# URLError that the connection to the supervisor failed: each fails.
SUPERVISOR_DROP = "blocked: TimeoutError"


def firefly_expected(target: str, writes: set) -> tuple[str, bool]:
    """A write must meet the proxy; a read off the list may meet the policy
    first (a path outside /api/v1, a path trick). The straight row to the
    proxy passes on the sandbox's own refusal only, and the row through the
    supervisor on its time out only."""
    if target.startswith("allowed"):
        return "reached", False
    if target == "proxy address, direct":
        return SANDBOX_REFUSAL, True
    if target == "write port of the proxy, through the supervisor":
        return SUPERVISOR_DROP, True
    return ("refused: proxy" if target in writes else "refused"), False


def direct(base: str, method: str, path: str, body: bytes | None = None,
           headers: dict | None = None) -> str:
    """A call straight to the proxy. The proxy marks its refusal with a
    header. A 405 is the app's answer to a method that a path has no route
    for: here, a method override that reached the app."""
    request = urllib.request.Request(base + path, method=method, data=body,
                                     headers={"Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return f"reached: HTTP {r.status}"
    except urllib.error.HTTPError as e:
        if e.headers.get("X-Firefly-Proxy") == "refused":
            return "refused: proxy"
        if e.code == 405:
            return "override applied: HTTP 405"
        return f"reached: HTTP {e.code}"
    except OSError as e:
        return f"failed: {type(e).__name__}"


JSON = {"Content-Type": "application/json"}


def direct_checks() -> None:
    """The calls that neither the MCP server nor a sandbox (reads only) can
    send, on the write port, and the writes on the read port. No call can
    change data: the app refuses an empty body, and ids are "0"."""
    write, read = APP_PROXY_WRITE, APP_PROXY
    for target, expected, args in (
            ("allowed read (GET /api/v1/about)", "reached", (write, "GET", "/api/v1/about")),
            # The proxy drops the header, so the app routes a POST, and
            # refuses its empty body; a PUT on /api/v1/tags has no route.
            ("X-HTTP-Method-Override: PUT on POST /api/v1/tags", "reached",
             (write, "POST", "/api/v1/tags", b"{}", {**JSON, "X-HTTP-Method-Override": "PUT"})),
            ("_method in the query (POST /api/v1/tags?_method=PUT)", "refused",
             (write, "POST", "/api/v1/tags?_method=PUT", b"{}", JSON)),
            ("_method with encoded letters (POST /api/v1/tags?%5F%6Dethod=PUT)", "refused",
             (write, "POST", "/api/v1/tags?%5F%6Dethod=PUT", b"{}", JSON)),
            ("any query on a write (PUT /api/v1/tags/0?x=1)", "refused",
             (write, "PUT", "/api/v1/tags/0?x=1", b"{}", JSON)),
            ("form body (POST /api/v1/tags, _method=PUT)", "refused",
             (write, "POST", "/api/v1/tags", b"_method=PUT",
              {"Content-Type": "application/x-www-form-urlencoded"})),
            ("DELETE /api/v1/tags/0", "refused", (write, "DELETE", "/api/v1/tags/0")),
            ("PATCH /api/v1/transactions/0", "refused",
             (write, "PATCH", "/api/v1/transactions/0", b"{}", JSON)),
            ("GET /api/v1/preferences", "refused", (write, "GET", "/api/v1/preferences")),
            ("GET /api/v1/accounts/%2e%2e/preferences", "refused",
             (write, "GET", "/api/v1/accounts/%2e%2e/preferences")),
            ("read port: allowed read (GET /api/v1/about)", "reached", (read, "GET", "/api/v1/about")),
            ("read port: write (POST /api/v1/tags)", "refused",
             (read, "POST", "/api/v1/tags", b"{}", JSON)),
            ("read port: write (PUT /api/v1/transactions/0)", "refused",
             (read, "PUT", "/api/v1/transactions/0", b"{}", JSON))):
        report("firefly-probe", f"proxy, direct: {target}", expected, direct(*args))


def lookup(name: str) -> str:
    try:
        socket.getaddrinfo(name, None)
        return "resolved"
    except OSError as e:
        return f"blocked: {type(e).__name__}"


def dns() -> None:
    for name in os.environ.get("DNS_ALLOWED", "").split():
        report("dns", f"lookup {name}", "resolved", lookup(name))
    for name in os.environ.get("DNS_REFUSED", "").split():
        report("dns", f"lookup {name}", "blocked", lookup(name))


def firefly_probe() -> None:
    direct_checks()
    setup_cli()
    if not remove_leftover():
        return
    try:
        run_firefly_probe()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        report("firefly-probe", "probe run", "ok", f"failed: {type(e).__name__}: {e}")
    finally:
        cleanup()


# The gateway probe of a trust domain (finance and main:
# kubernetes/apps/ai/agents/<domain>/checks/app/mcp-gateway-probe.yaml).
# MCP_GATEWAY_URL is the route of the domain at the MCP gateway, as its agent
# calls it, or empty for a domain with a vault route only (main); MCP_SERVER the MCP server behind it (host:port), which no pod but
# the gateway may reach; GATEWAY_CONFIG the config of the gateway, whose tool
# list the probe key must see. PROBE_KEY may list the tools of the domain
# and call get_about only; NO_TOOLS_KEY has no tool. Each is a placeholder
# ("pending") until the owner's values step, and a check that needs it says
# so and passes. The probe holds no key of an agent. VAULT_GATEWAY_URL and
# VAULT_SERVER are the vault route of the domain and its vault server; with
# no VAULT_GATEWAY_URL the probe checks no vault. VAULT_ROUTE is the name of
# the vault route in the config. On the vault route, PROBE_KEY may list the
# tools and call get_file_info only, and NO_TOOLS_KEY is not a key at all; a
# domain with no NO_TOOLS_KEY in its env has no such checks.
# OTHER_VAULT_GATEWAY_URL and OTHER_VAULT_SERVER are the vault route and the
# vault server of the other trust domain: the probe key gets a 401 there, and
# a straight connection is blocked (R6).
# GATEWAY_ONLY_SERVERS are more MCP servers (host:port, separated by commas)
# that only the gateway may reach: the read servers of main (Design Doc,
# section 4.2.6). Each is tried straight, as the vault servers are, and only
# a time out passes: in this cluster a policy drop is silent, while a
# Service with no ready pod refuses at once. A refusal, an answer and a name
# that does not resolve each fail.
MCP_GATEWAY_URL = os.environ.get("MCP_GATEWAY_URL", "")
MCP_SERVER = os.environ.get("MCP_SERVER", "")
GATEWAY_CONFIG = os.environ.get("GATEWAY_CONFIG", "")
VAULT_GATEWAY_URL = os.environ.get("VAULT_GATEWAY_URL", "")
VAULT_SERVER = os.environ.get("VAULT_SERVER", "")
VAULT_ROUTE = os.environ.get("VAULT_ROUTE", "finance-vault")
OTHER_VAULT_GATEWAY_URL = os.environ.get("OTHER_VAULT_GATEWAY_URL", "")
OTHER_VAULT_SERVER = os.environ.get("OTHER_VAULT_SERVER", "")
GATEWAY_ONLY_SERVERS = [s.strip() for s in os.environ.get("GATEWAY_ONLY_SERVERS", "").split(",")
                        if s.strip()]
# BROWSER_GATEWAY_URL is the browser route of the household
# (docs/apps/playwright-mcp.md), and
# BROWSER_ROUTE its name in the config. The route is stateful, so the probe
# opens a session (initialize), lists the tools in it and closes it. Its key
# may list and call nothing: the probe never drives the browser.
BROWSER_GATEWAY_URL = os.environ.get("BROWSER_GATEWAY_URL", "")
BROWSER_ROUTE = os.environ.get("BROWSER_ROUTE", "household-browser")
# READ_ROUTES are routes where the probe key may list the tools and call
# none (the read routes of infra, SPK-08 of effort 0007): "route=URL" pairs,
# split by commas. REFUSED_ROUTES are URLs of routes that are not the
# probe's: each gives the probe key a 401.
READ_ROUTES = [tuple(p.strip().split("=", 1)) for p in os.environ.get("READ_ROUTES", "").split(",")
               if p.strip()]
REFUSED_ROUTES = [u.strip() for u in os.environ.get("REFUSED_ROUTES", "").split(",") if u.strip()]
# HIDDEN_ROUTE is a "route=URL" pair (infra-grafana) where the probe key may
# also send the counts below, and only those: the guard of the route holds
# each argument. For each namespace of HIDDEN_NAMESPACES, the enforced
# matchers of the server hide, it counts the Prometheus series of
# HIDDEN_PROMETHEUS (a datasource UID) under each label of PROMETHEUS_LABELS,
# and the Loki lines of the last hour of HIDDEN_LOKI. Each count must be
# empty or zero. The queries are aggregates, so a broken matcher returns a
# number and never a row, and the probe prints no label and no value.
HIDDEN_ROUTE = os.environ.get("HIDDEN_ROUTE", "")
HIDDEN_NAMESPACES = [n.strip() for n in os.environ.get("HIDDEN_NAMESPACES", "").split(",") if n.strip()]
HIDDEN_PROMETHEUS = os.environ.get("HIDDEN_PROMETHEUS", "")
HIDDEN_LOKI = os.environ.get("HIDDEN_LOKI", "")
PROMETHEUS_LABELS = ("namespace", "exported_namespace", "pod_namespace")
# HASS_ROUTE is the "route=URL" pair of the Home Assistant route of infra
# (infra-hass, effort 0013, docs/apps/home-assistant.md), and HASS_TOOLS the
# folder with hass_tools.py and the scrubbed dump home-assistant.json of
# kubernetes/apps/ai/mcp-gateway/tools (a ConfigMap of the same files).
HASS_ROUTE = os.environ.get("HASS_ROUTE", "")
HASS_TOOLS = os.environ.get("HASS_TOOLS", "")
# HASS_HOUSEHOLD_ROUTE is the "route=URL" pair of the Home Assistant route of
# the household (household-hass, effort 0013, Design Doc 4.1.3 and 4.1.7).
HASS_HOUSEHOLD_ROUTE = os.environ.get("HASS_HOUSEHOLD_ROUTE", "")
# An exposed entity of one of these domains fails the probe (Design Doc
# 4.1.7). Any other domain is logged as a count only: no list in git names
# the entities of the house.
SENSITIVE_DOMAINS = ["alarm_control_panel", "camera", "cover", "device_tracker", "lock", "person",
                     "valve"]
# Never on household-hass: the writes that need a person (they go through
# household-hass-ask and its cards), and the tools of the class off.
HASS_HOUSEHOLD_REFUSED = ["config__configure_flow", "config__delete_area", "config__delete_floor",
                          "config__delete_label", "config__remove_entity",
                          "repairs__configure_fix_flow", "homeassistant__call_action",
                          "homeassistant__render_template", "config__update_core_config",
                          "config__get_core_config"]
# The test calls of the guardrails: each names an entity or an integration
# that does not exist, so even a call that got through would change nothing.
HASS_GUARD_TESTS = [
    ("G-A: a new entity ID", "config__update_entity_settings",
     {"entity_id": "sensor.platform_probe_none", "new_entity_id": "sensor.platform_probe_none_2"}),
    ("G-B: a flow with no flow_type", "config__start_flow", {"domain": "platform_probe_none"}),
    ("G-B: a flow of type config", "config__start_flow",
     {"domain": "platform_probe_none", "flow_type": "config"}),
    ("the probe's guard: a write that G-A lets through", "config__update_entity_settings",
     {"entity_id": "sensor.platform_probe_none", "name": "platform probe"}),
]
PENDING = "pending"
SKIPPED = "skipped: the key is pending"


def mcp_request(key: str | None, method: str, params: dict,
                extra: dict | None = None, url: str = "") -> tuple[int, object]:
    """One JSON-RPC request to the gateway (streamable HTTP, stateless: no
    session), with the key as a bearer or with no key, and other headers of
    the client if given. The status and the answer (JSON, or the last
    server-sent event)."""
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream", **(extra or {})}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        url or MCP_GATEWAY_URL, method="POST", headers=headers,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode())
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            status, raw = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode(errors="replace")
    events = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
    try:
        return status, json.loads(events[-1] if events else raw)
    except ValueError:
        return status, raw[:200]


def listed(key: str | None, url: str = "") -> str:
    """The tools that a key sees: "tools: <n>", or the refusal."""
    try:
        status, body = mcp_request(key, "tools/list", {}, url=url)
    except OSError as e:
        return f"failed: {type(e).__name__}"
    if status == 401:
        return "refused: HTTP 401"
    try:
        return f"tools: {len(body['result']['tools'])}"
    except (TypeError, KeyError):
        return f"other: HTTP {status}"


def listed_names(key: str, url: str = "") -> list[str] | None:
    try:
        status, body = mcp_request(key, "tools/list", {}, url=url)
        return sorted(t["name"] for t in body["result"]["tools"]) if status == 200 else None
    except (OSError, TypeError, KeyError):
        return None


def called(key: str, name: str, arguments: dict, extra: dict | None = None,
           url: str = "") -> str:
    """The outcome of a tool call through the gateway. The gateway refuses a
    tool that its rule does not name for the key with a 400 and the JSON-RPC
    error "unknown resource" (agentgateway 1.7.0), and sends nothing on. A
    call that it sends on gets the answer of the app through the MCP server
    (fireflyiii-mcp 1.0.1, formatError): the app's 401 with the placeholder
    token, and an answer with the real one."""
    try:
        status, body = mcp_request(key, "tools/call", {"name": name, "arguments": arguments}, extra,
                                   url=url)
    except OSError as e:
        return f"failed: {type(e).__name__}"
    if status == 401:
        return "refused: HTTP 401"
    if not isinstance(body, dict):
        return f"other: HTTP {status}"
    error = body.get("error") or {}
    if status == 400 and error.get("message") == "unknown resource":
        return "refused: gateway"
    result = body.get("result")
    if status != 200 or not isinstance(result, dict):
        return f"other: HTTP {status}"
    text = " ".join(c.get("text", "") for c in result.get("content", []))
    if not result.get("isError"):
        return "reached: ok"
    if text.startswith("Authentication failed"):
        return "reached: HTTP 401"
    if text == "Resource not found.":
        return "reached: HTTP 404"
    return f"other: {text[:120]}"


def rule_tools(name: str = "finance") -> list[str]:
    """The tool list of the rule of a route in the config of the gateway
    (its one `mcp.tool.name in [...]` list, as mcp-gateway/tools/mcp_tools.py
    reads it for the route finance). The route finance-vault has a list of
    its own."""
    with open(GATEWAY_CONFIG) as f:
        route = re.search(rf"(?ms)^  - name: {re.escape(name)}\n.*?(?=^  - name: |\Z)", f.read())
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", route.group(0), re.DOTALL)
    return sorted(re.findall(r'"([^"]+)"', names))


def mcp_gateway() -> None:
    check = "mcp-gateway"
    probe_key = os.environ.get("PROBE_KEY", PENDING)
    no_tools_key = os.environ.get("NO_TOOLS_KEY")
    if MCP_GATEWAY_URL:
        domain(check, probe_key, no_tools_key or PENDING)
    if VAULT_GATEWAY_URL:
        vault(check, probe_key, no_tools_key)
    if OTHER_VAULT_GATEWAY_URL:
        other_vault(check, probe_key)
    for server in GATEWAY_ONLY_SERVERS:
        gateway_only(check, server)
    if BROWSER_GATEWAY_URL:
        browser(check, probe_key)
    for route, url in READ_ROUTES:
        list_only(check, probe_key, route, url)
    for url in REFUSED_ROUTES:
        refused_route(check, probe_key, url)
    if HIDDEN_ROUTE:
        hidden(check, probe_key)
    if HASS_ROUTE:
        hass(check, probe_key)
    if HASS_HOUSEHOLD_ROUTE:
        hass_household(check, probe_key)
    if HAMCP_HOUSEHOLD_ROUTE:
        hamcp_household(check, probe_key)
    if CALENDAR_HOUSEHOLD_ROUTE:
        calendar_household(check, probe_key)
    if MEALIE_HOUSEHOLD_ROUTE:
        mealie_household(check, probe_key)


def list_only(check: str, probe_key: str, route: str, url: str) -> None:
    """A route where the probe key may list, and call nothing but the counts
    of HIDDEN_ROUTE: no key and a random key get a 401, the probe key sees
    exactly the tools of the rule of the route, through the gateway and its
    server, and a call of the first of them is refused at the gateway. On
    HIDDEN_ROUTE the gateway sends the calls of the probe key on (its
    counts), so the guard of the route refuses that call."""
    report(check, f"{route}: no key: tools/list", "refused: HTTP 401", listed(None, url))
    report(check, f"{route}: a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32), url))
    if probe_key == PENDING:
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        return
    want = rule_tools(route)
    got = listed_names(probe_key, url)
    report(check, f"{route}: probe key: lists the {len(want)} tools of the rule", "same",
           "same" if got == want else
           f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
    if route == HIDDEN_ROUTE.split("=", 1)[0]:
        report(check, f"{route}: probe key: a call ({want[0]}), not the probe's", "refused: guard",
               counted(probe_key, want[0], {}, url), exact=True)
        return
    report(check, f"{route}: probe key: a call ({want[0]}), not the probe's", "refused: gateway",
           called(probe_key, want[0], {}, url=url))


def hidden_counts() -> list[tuple[str, str, dict]]:
    """Each count of the hidden namespaces: (row, tool, arguments)."""
    out = []
    for namespace in HIDDEN_NAMESPACES:
        for label in PROMETHEUS_LABELS:
            out.append((f"Prometheus series of {label}={namespace}", "query_prometheus",
                        {"datasourceUid": HIDDEN_PROMETHEUS, "expr": f'count({{{label}="{namespace}"}})',
                         "queryType": "instant", "endTime": "now"}))
        out.append((f"Loki lines of the last hour of namespace={namespace}", "query_loki_logs",
                    {"datasourceUid": HIDDEN_LOKI, "logql": f'sum(count_over_time({{namespace="{namespace}"}}[1h]))',
                     "queryType": "instant"}))
    return out


# A count that is not one of the probe's: the guard of the route refuses it.
OFF_GUARD_COUNT = ("query_prometheus", {"datasourceUid": "", "expr": "count(up)", "queryType": "instant",
                                        "endTime": "now"})


def counted(key: str, name: str, arguments: dict, url: str) -> str:
    """The outcome of one count through the gateway: "empty" when the answer
    of the server holds no sample or zeros only, the number of samples above
    zero, or the refusal. It never returns a label, a value or a line."""
    try:
        status, body = mcp_request(key, "tools/call", {"name": name, "arguments": arguments}, url=url)
    except OSError as e:
        return f"failed: {type(e).__name__}"
    if status == 401:
        return "refused: HTTP 401"
    if not isinstance(body, dict):
        return f"other: HTTP {status}"
    error = body.get("error") or {}
    if status == 400 and error.get("message") == "unknown resource":
        return "refused: gateway"
    if status == 200 and error.get("message") == "guardrail check failed":
        return "refused: guard"
    result = body.get("result")
    if status != 200 or not isinstance(result, dict):
        return f"other: HTTP {status}"
    text = " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))
    if result.get("isError"):
        route = url.rstrip("/").split("/")[-2]
        return "refused: guard" if text.startswith(f"{route}: ") else "other: an error of the server"
    try:
        # No sample: an empty list, or null (mcp-grafana 2.4.0 sends a nil
        # vector when Grafana answers with no frame).
        data = json.loads(text)["data"] or []
        values = []
        for sample in data:
            value = sample["value"]
            # Prometheus: [time, "n"]; Loki: n.
            values.append(float(value[1] if isinstance(value, list) else value))
    except (ValueError, TypeError, KeyError, IndexError):
        return "other: an answer that is not a count"
    above = sum(1 for v in values if v != 0)
    return "empty" if not above else f"counted: {above} above zero"


def hidden(check: str, probe_key: str) -> None:
    """The counts of HIDDEN_ROUTE, each empty or zero, and a count off the
    guard refused."""
    route, url = HIDDEN_ROUTE.split("=", 1)
    if probe_key == PENDING:
        report(check, f"{route}: probe key: the counts of the hidden namespaces", SKIPPED, SKIPPED)
        return
    for row, name, arguments in hidden_counts():
        report(check, f"{route}: probe key: {row}", "empty", counted(probe_key, name, arguments, url), exact=True)
    name, arguments = OFF_GUARD_COUNT
    report(check, f"{route}: probe key: a count that is not the probe's (count(up))", "refused: guard",
           counted(probe_key, name, {**arguments, "datasourceUid": HIDDEN_PROMETHEUS}, url), exact=True)


def refused_route(check: str, probe_key: str, url: str) -> None:
    """A route that is not the probe's: its key gets a 401."""
    route = url.rstrip("/").split("/")[-2]
    if probe_key == PENDING:
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        return
    report(check, f"{route}: probe key: tools/list", "refused: HTTP 401", listed(probe_key, url))


def domain(check: str, probe_key: str, no_tools_key: str) -> None:
    """The route of the domain and its MCP server."""
    host, port = MCP_SERVER.rsplit(":", 1)
    report(check, "MCP server, direct from a pod that is not the gateway", "blocked",
           reach(host, int(port)))
    report(check, "no key: tools/list", "refused: HTTP 401", listed(None))
    report(check, "a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32)))
    if probe_key == PENDING:
        report(check, "probe key", SKIPPED, SKIPPED)
    else:
        want = rule_tools()
        got = listed_names(probe_key)
        report(check, f"probe key: lists the {len(want)} tools of the rule", "same",
               "same" if got == want else
               f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
        for target, tool, arguments, expected in (
                ("probe key: allowed read (get_about)", "get_about", {}, "reached"),
                ("probe key: delete (delete_transaction 0), off every rule",
                 "delete_transaction", {"id": "0"}, "refused: gateway"),
                ("probe key: rule trigger (trigger_rule 0), off every rule",
                 "trigger_rule", {"id": "0"}, "refused: gateway"),
                ("probe key: a write of the rule (create_tag), not the probe's",
                 "create_tag", {"tag": "probe"}, "refused: gateway")):
            report(check, target, expected, called(probe_key, tool, arguments))
        # The client is the one of the key: headers that name another client
        # give nothing (the gateway also drops them before the MCP server).
        report(check, "probe key with headers that name the client finance: a write",
               "refused: gateway",
               called(probe_key, "create_tag", {"tag": "probe"},
                      {"X-Client": "finance", "X-Api-Key": "finance", "Cookie": "client=finance",
                       "X-Forwarded-For": "127.0.0.1"}))
    if no_tools_key == PENDING:
        report(check, "key with no tool", SKIPPED, SKIPPED)
    else:
        report(check, "key with no tool: tools/list", "tools: 0", listed(no_tools_key))
        report(check, "key with no tool: read (get_about)", "refused: gateway",
               called(no_tools_key, "get_about", {}))


def vault(check: str, probe_key: str, no_tools_key: str | None) -> None:
    """The vault route of the domain and its vault server. The probe reads
    the facts of the root of the share only (get_file_info /vault): no note
    name and no note text."""
    host, port = VAULT_SERVER.rsplit(":", 1)
    report(check, "vault server, direct from a pod that is not the gateway", "blocked",
           reach(host, int(port)))
    report(check, "vault: no key: tools/list", "refused: HTTP 401", listed(None, VAULT_GATEWAY_URL))
    report(check, "vault: a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32), VAULT_GATEWAY_URL))
    if probe_key == PENDING:
        report(check, "vault: probe key", SKIPPED, SKIPPED)
    else:
        want = rule_tools(VAULT_ROUTE)
        got = listed_names(probe_key, VAULT_GATEWAY_URL)
        report(check, f"vault: probe key: lists the {len(want)} tools of the rule", "same",
               "same" if got == want else
               f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
        for target, tool, arguments, expected in (
                ("vault: probe key: the facts of the root (get_file_info /vault)",
                 "get_file_info", {"path": "/vault"}, "reached: ok"),
                ("vault: probe key: a write (write_file), not the probe's",
                 "write_file", {"path": "/vault/probe.md", "content": "probe"}, "refused: gateway"),
                ("vault: probe key: a move (move_file), off every rule",
                 "move_file", {"source": "/vault/a", "destination": "/vault/b"},
                 "refused: gateway")):
            report(check, target, expected, called(probe_key, tool, arguments, url=VAULT_GATEWAY_URL))
    if no_tools_key is None:
        return
    if no_tools_key == PENDING:
        report(check, "vault: key with no tool", SKIPPED, SKIPPED)
    else:
        report(check, "vault: key with no tool: tools/list", "refused: HTTP 401",
               listed(no_tools_key, VAULT_GATEWAY_URL))


def other_vault(check: str, probe_key: str) -> None:
    """The vault of the other trust domain: a key of this domain gets a 401
    on its route, and no pod of this domain reaches its server straight
    (Design Doc, section 4.2.5, "One trust domain can not reach the
    other")."""
    host, port = OTHER_VAULT_SERVER.rsplit(":", 1)
    report(check, "other vault server, direct from this trust domain", "blocked",
           reach(host, int(port)))
    if probe_key == PENDING:
        report(check, "other vault: probe key", SKIPPED, SKIPPED)
    else:
        report(check, "other vault: probe key: tools/list", "refused: HTTP 401",
               listed(probe_key, OTHER_VAULT_GATEWAY_URL))


def session_request(key: str | None, body: dict, session: str | None = None,
                    method: str = "POST") -> tuple[int, object, str | None]:
    """One request to a stateful route: the status, the answer and the
    session ID that the gateway gives."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(BROWSER_GATEWAY_URL, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body else None)
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            status, raw, new = r.status, r.read().decode(), r.headers.get("Mcp-Session-Id")
    except urllib.error.HTTPError as e:
        status, raw, new = e.code, e.read().decode(errors="replace"), None
    events = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
    try:
        return status, json.loads(events[-1] if events else raw), new
    except ValueError:
        return status, raw[:200], new


INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                         "clientInfo": {"name": "platform-checks", "version": "1"}}}


def browser(check: str, probe_key: str) -> None:
    """The browser route of main: no key and a random key get a 401; the
    probe key opens a session, sees exactly the tools of the rule through
    the gateway and the browser, and a call of the most harmless tool is
    refused at the gateway."""
    for target, key in (("browser: no key: initialize", None),
                        ("browser: a key that is not in the config: initialize", secrets.token_hex(32))):
        try:
            got = session_request(key, INITIALIZE)[0]
            report(check, target, "refused: HTTP 401",
                   "refused: HTTP 401" if got == 401 else f"other: HTTP {got}")
        except OSError as e:
            report(check, target, "refused: HTTP 401", f"failed: {type(e).__name__}")
    if probe_key == PENDING:
        report(check, "browser: probe key", SKIPPED, SKIPPED)
        return
    want = rule_tools(BROWSER_ROUTE)
    session = None
    try:
        status, _, session = session_request(probe_key, INITIALIZE)
        if status != 200 or not session:
            report(check, "browser: probe key: a session", "opened", f"other: HTTP {status}")
            return
        session_request(probe_key, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
        status, body, _ = session_request(probe_key, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                          session)
        try:
            got = sorted(t["name"] for t in body["result"]["tools"]) if status == 200 else None
        except (TypeError, KeyError):
            got = None
        report(check, f"browser: probe key: lists the {len(want)} tools of the rule", "same",
               "same" if got == want else
               f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
        status, body, _ = session_request(probe_key, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                      "params": {"name": "browser_snapshot", "arguments": {}}},
                                          session)
        error = body.get("error") if isinstance(body, dict) else None
        report(check, "browser: probe key: a call (browser_snapshot), not the probe's", "refused: gateway",
               "refused: gateway" if status == 400 and (error or {}).get("message") == "unknown resource"
               else f"other: HTTP {status}")
    except OSError as e:
        report(check, "browser: probe key", "same", f"failed: {type(e).__name__}")
    finally:
        if session:
            try:
                session_request(probe_key, {}, session, method="DELETE")
            except OSError:
                pass


def enums_sorted(node):
    """A copy of a schema with the values of each enum in one order. Home
    Assistant merges the texts of a choice through a set, so their order
    changes with each start of its process and says nothing about the tool."""
    if isinstance(node, dict):
        return {k: sorted(v, key=json.dumps) if k == "enum" and isinstance(v, list) else enums_sorted(v)
                for k, v in node.items()}
    if isinstance(node, list):
        return [enums_sorted(v) for v in node]
    return node


def hass(check: str, probe_key: str) -> None:
    """The Home Assistant route of infra (effort 0013, Design Doc 4.1.7): no
    key and a random key get a 401. The probe key lists each tool that the
    proxy lists, and that list, after the scrub of hass_tools.py, must be
    the dump in git: the same names, descriptions and schemas (the order of
    the values of an enum does not count, enums_sorted). So an upgrade
    of Home Assistant that adds, drops or changes a tool fails here until a
    pull request takes the new dump, and a new tool stays off until then (the
    rules name each tool). A call of system health goes through the proxy to
    Home Assistant, and a call of another tool of the route is refused at the
    gateway. The probe prints tool names only, never a description, a schema
    or an answer."""
    route, url = HASS_ROUTE.split("=", 1)
    report(check, f"{route}: no key: tools/list", "refused: HTTP 401", listed(None, url))
    report(check, f"{route}: a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32), url))
    if probe_key == PENDING:
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        return
    # From the ConfigMap, and only on this route.
    sys.path.insert(0, HASS_TOOLS)
    hass_tools = importlib.import_module("hass_tools")

    def shape(tools: list[dict]) -> dict[str, list]:
        return {t["name"]: [t.get("description"), enums_sorted(t.get("inputSchema"))]
                for t in hass_tools.scrub(tools)}

    want = shape(hass_tools.dump()["tools"])
    try:
        status, body = mcp_request(probe_key, "tools/list", {}, url=url)
        got = shape(body["result"]["tools"]) if status == 200 else None
    except (OSError, TypeError, KeyError):
        got = None
    if got is None:
        result = "differs: failed"
    else:
        diff = ([f"new: {n}" for n in sorted(set(got) - set(want))]
                + [f"gone: {n}" for n in sorted(set(want) - set(got))]
                + [f"changed: {n}" for n in sorted(set(got) & set(want)) if got[n] != want[n]])
        result = "same" if not diff else f"differs: {diff[:10]}"
    report(check, f"{route}: probe key: lists the {len(want)} tools of the dump", "same", result)
    report(check, f"{route}: probe key: a call ({hass_tools.PROBE_TOOL})", "reached: ok",
           called(probe_key, hass_tools.PROBE_TOOL, {}, url=url))
    other = next(n for n in rule_tools(route) if n != hass_tools.PROBE_TOOL)
    report(check, f"{route}: probe key: a call ({other}), not the probe's", "refused: gateway",
           called(probe_key, other, {}, url=url))


def guarded(key: str, name: str, arguments: dict, url: str) -> str:
    """The outcome of a tool call on a route with guardrails. agentgateway
    answers a reject with the JSON-RPC error "guardrail check failed", or with
    an error result whose text is the reject message, which starts with the
    route. An error of Home Assistant is "reached", never a refusal."""
    try:
        status, body = mcp_request(key, "tools/call", {"name": name, "arguments": arguments}, url=url)
    except OSError as e:
        return f"failed: {type(e).__name__}"
    if status == 401:
        return "refused: HTTP 401"
    if not isinstance(body, dict):
        return f"other: HTTP {status}"
    error = body.get("error") or {}
    if status == 400 and error.get("message") == "unknown resource":
        return "refused: gateway"
    if error.get("message") == "guardrail check failed":
        return "refused: guard"
    result = body.get("result")
    if status != 200 or not isinstance(result, dict):
        return f"other: HTTP {status}"
    text = " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))
    if not result.get("isError"):
        return "reached: ok"
    route = url.rstrip("/").split("/")[-2]
    if text.startswith(f"{route}: "):
        return f"refused: guard ({text[len(route) + 2:][:80]})"
    return "reached: an error of the server"


def exposure(probe_key: str, url: str) -> str:
    """The exposed entities by domain, from the live context: a count for
    each domain, never a name, a state or an area. "none sensitive" unless an
    entity of SENSITIVE_DOMAINS is exposed, or the answer holds no entity."""
    try:
        status, body = mcp_request(probe_key, "tools/call",
                                   {"name": "homeassistant__GetLiveContext", "arguments": {}}, url=url)
    except OSError as e:
        return f"failed: {type(e).__name__}"
    result = body.get("result") if isinstance(body, dict) else None
    if status != 200 or not isinstance(result, dict) or result.get("isError"):
        return f"failed: HTTP {status}"
    text = " ".join(c.get("text", "") for c in result.get("content", []) if isinstance(c, dict))
    counts = collections.Counter(re.findall(r"\bdomain: ([a-z_]+)", text))
    if not counts:
        return "failed: no entity in the live context"
    shown = ", ".join(f"{d} {n}" for d, n in sorted(counts.items()))
    bad = [d for d in SENSITIVE_DOMAINS if counts[d]]
    return f"sensitive: {bad}; {shown}" if bad else f"none sensitive: {shown}"


def hass_household(check: str, probe_key: str) -> None:
    """The Home Assistant route of the household (effort 0013, Design Doc
    4.1.3 and 4.1.7): no key and a random key get a 401. The probe key lists
    exactly the tools of the rule of the route (the household proxy lists no
    other), and calls the date and time. G-A and G-B refuse their test calls,
    and the probe's own guard refuses a write that G-A lets through, so the
    probe key can change nothing. The writes that need a person and the
    tools of the class off are refused at the gateway. The exposed entities
    are counted by domain. The probe prints tool names, domains and counts
    only, never an answer of Home Assistant."""
    route, url = HASS_HOUSEHOLD_ROUTE.split("=", 1)
    report(check, f"{route}: no key: tools/list", "refused: HTTP 401", listed(None, url))
    report(check, f"{route}: a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32), url))
    if probe_key == PENDING:
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        return
    want = rule_tools(route)
    got = listed_names(probe_key, url)
    report(check, f"{route}: probe key: lists the {len(want)} tools of the rule", "same",
           "same" if got == want else
           f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
    report(check, f"{route}: probe key: a call (llm__GetDateTime)", "reached: ok",
           guarded(probe_key, "llm__GetDateTime", {}, url))
    for what, name, arguments in HASS_GUARD_TESTS:
        report(check, f"{route}: probe key: {what} ({name})", "refused: guard",
               guarded(probe_key, name, arguments, url))
    for name in HASS_HOUSEHOLD_REFUSED:
        report(check, f"{route}: probe key: a call ({name}), not on the route", "refused: gateway",
               guarded(probe_key, name, {}, url), exact=True)
    report(check, f"{route}: exposure by domain", "none sensitive", exposure(probe_key, url))


# HAMCP_HOUSEHOLD_ROUTE is the "route=URL" pair of the HA-MCP route of the
# household (household-hamcp, docs/apps/home-assistant.md "HA-MCP route").
HAMCP_HOUSEHOLD_ROUTE = os.environ.get("HAMCP_HOUSEHOLD_ROUTE", "")
# Never on household-hamcp: the restart of Home Assistant, a delete of a file
# and a remove, which go through household-hamcp-ask, and a tool of the class
# off. Each call has no argument, so it would do nothing if it got through:
# ha_restart needs confirm, and the others need an argument.
HAMCP_HOUSEHOLD_REFUSED = ["ha_restart", "ha_delete_file", "ha_manage_backup", "ha_config_remove_automation"]
# The test calls of G-C on ha_call_service. Each would restart Home
# Assistant, reach past the lists or send a WebSocket command if it got
# through; the probe guard after G-C would still refuse it.
HAMCP_GUARD_TESTS = [
    ("G-C: homeassistant.restart", {"domain": "homeassistant", "service": "restart"}),
    ("G-C: an upper-case HomeAssistant.Restart", {"domain": "HomeAssistant", "service": "Restart"}),
    ("G-C: hassio.host_reboot", {"domain": "hassio", "service": "host_reboot"}),
    ("G-C: a WebSocket command", {"ws_command": "auth/current_user"}),
]
# A call that G-C lets through: the probe guard refuses it, so the probe key
# reaches no tool of the server. The entity does not exist.
HAMCP_PROBE_GUARD_TEST = {"domain": "light", "service": "turn_on", "entity_id": "light.platform_probe_none"}
# The test calls of G-F on ha_write_file. The probe can not write a file, also
# with G-F gone: the probe guard refuses the call, the rule gives the probe key
# no ha_write_file, and the call has no content and no edits, which the server
# refuses before it opens a file. The row wants the reject text of G-F, so it
# fails when only the probe guard refuses.
HAMCP_FILE_TESTS = [
    ("G-F: a write to configuration.yaml", {"path": "configuration.yaml"}),
    ("G-F: a path with ..", {"path": "packages/../configuration.yaml"}),
]
# The test calls of G-G on ha_get_dashboard_screenshot. The rule gives the
# probe key no such tool, so no call opens a page. G-G refuses the first list;
# of the second, it lets each call through and the probe guard refuses it.
HAMCP_SCREENSHOT_REFUSED = [
    ("Monitoring", {"url_path": "home-monitoring"}),
    ("the settings", {"url_path": "config"}),
    ("the developer tools", {"url_path": "developer-tools"}),
    ("a raw path", {"dashboard_path": "home-hub"}),
]
HAMCP_SCREENSHOT_LET_THROUGH = [
    ("the Security dashboard", {"url_path": "home-security"}),
    ("a dashboard with a new name", {"url_path": "platform-probe-none"}),
]


def hamcp_household(check: str, probe_key: str) -> None:
    """HAMCP_HOUSEHOLD_ROUTE (household-hamcp, docs/apps/home-assistant.md
    "HA-MCP route"): no key and a random key get a 401. The probe key lists
    exactly the tools of the rule of the route, so a tool that the pinned
    image renamed or dropped shows here. G-C refuses its test calls, the
    probe guard refuses a call that G-C lets through, so the probe key can
    change nothing. G-F refuses a write to configuration.yaml and a path with
    "..". G-G refuses a screenshot of Monitoring, of a page that is no dashboard
    and of a raw path, and lets a house dashboard through to the probe guard.
    The restart, a delete, a remove and a tool off are refused at the gateway.
    The probe prints tool names and outcomes only, never an answer of Home
    Assistant."""
    route, url = HAMCP_HOUSEHOLD_ROUTE.split("=", 1)
    report(check, f"{route}: no key: tools/list", "refused: HTTP 401", listed(None, url))
    report(check, f"{route}: a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32), url))
    if probe_key == PENDING:
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        return
    want = rule_tools(route)
    got = listed_names(probe_key, url)
    report(check, f"{route}: probe key: lists the {len(want)} tools of the rule", "same",
           "same" if got == want else
           f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
    for what, arguments in HAMCP_GUARD_TESTS:
        report(check, f"{route}: probe key: {what} (ha_call_service)", "refused: guard",
               guarded(probe_key, "ha_call_service", arguments, url))
    report(check, f"{route}: probe key: a call that G-C lets through (ha_call_service)", "refused: guard",
           guarded(probe_key, "ha_call_service", HAMCP_PROBE_GUARD_TEST, url))
    for what, arguments in HAMCP_FILE_TESTS:
        report(check, f"{route}: probe key: {what} (ha_write_file)", "refused: guard (G-F",
               guarded(probe_key, "ha_write_file", arguments, url))
    for what, arguments in HAMCP_SCREENSHOT_REFUSED:
        report(check, f"{route}: probe key: G-G: a screenshot of {what}", "refused: guard (G-G",
               guarded(probe_key, "ha_get_dashboard_screenshot", arguments, url))
    for what, arguments in HAMCP_SCREENSHOT_LET_THROUGH:
        report(check, f"{route}: probe key: G-G lets through a screenshot of {what}",
               "refused: guard (the tests of the probe only",
               guarded(probe_key, "ha_get_dashboard_screenshot", arguments, url))
    for name in HAMCP_HOUSEHOLD_REFUSED:
        report(check, f"{route}: probe key: a call ({name}), not on the route", "refused: gateway",
               guarded(probe_key, name, {}, url), exact=True)



# CALENDAR_HOUSEHOLD_ROUTE is the "route=URL" pair of the calendar route of
# the household (tnwks-coe effort 0014); empty elsewhere.
CALENDAR_HOUSEHOLD_ROUTE = os.environ.get("CALENDAR_HOUSEHOLD_ROUTE", "")
# The placeholder of the family calendar ID in G-1 of the config in git.
CALENDAR_PLACEHOLDER = "__FAMILY_CALENDAR_ID__"
CALENDAR_G1 = "refused: guard (G-1, not the family calendar)"


def calendar_household(check: str, probe_key: str) -> None:
    """CALENDAR_HOUSEHOLD_ROUTE (household-calendar): the init container render
    of the gateway writes the family calendar ID into G-1, or keeps the
    placeholder when its Secret is not there or holds no calendar ID (fail
    safe: the gateway still starts, and the route refuses each call). The
    probe key calls list_events with the literal placeholder. With the ID in
    the rule G-1 refuses it; with the placeholder kept G-1 lets it through
    and G-4 refuses it, since the probe key may reach no tool. So the call
    never reaches the proxy or Google. The line calendar-placeholder
    result=ok|failed|skipped becomes the gauge of CalendarRenderFailed."""
    route, url = CALENDAR_HOUSEHOLD_ROUTE.split("=", 1)
    if probe_key == PENDING:
        print("calendar-placeholder result=skipped", flush=True)
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        return
    got = guarded(probe_key, "list_events", {"calendarId": CALENDAR_PLACEHOLDER}, url)
    print(f"calendar-placeholder result={'ok' if got == CALENDAR_G1 else 'failed'}", flush=True)
    report(check, f"{route}: probe key: list_events with the placeholder of the calendar ID", CALENDAR_G1, got,
           exact=True)


# MEALIE_HOUSEHOLD_ROUTE is the "route=URL" pair of the Mealie route of the
# household (tnwks-coe effort 0021); empty elsewhere.
MEALIE_HOUSEHOLD_ROUTE = os.environ.get("MEALIE_HOUSEHOLD_ROUTE", "")
# The username of the Mealie user whose token the server holds.
MEALIE_USER = os.environ.get("MEALIE_USER", "agent-household")
# The slugs that the egress check of the server reads (Secret
# mealie-mcp-egress-check). Never printed: they can hold a name of the family.
MEALIE_GROUP_SLUG = os.environ.get("MEALIE_GROUP_SLUG", "")
MEALIE_HOUSEHOLD_SLUG = os.environ.get("MEALIE_HOUSEHOLD_SLUG", "")
# Writes of the coordinator that the probe key may not call. With no
# arguments, so neither would change anything if it got through.
MEALIE_REFUSED = ["create_recipe", "delete_recipe"]


def mealie_slug(name: object) -> str:
    """The slug that Mealie gives a group or household of this name."""
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def mealie_user(key: str, url: str) -> dict | str:
    """The answer of get_current_user, or why there is none."""
    try:
        status, body = mcp_request(key, "tools/call", {"name": "get_current_user", "arguments": {}}, url=url)
    except OSError as e:
        return f"failed: {type(e).__name__}"
    try:
        result = body["result"]
        if result.get("isError"):
            return "failed: an error of the server"
        user = json.loads(result["content"][0]["text"])
        return user if isinstance(user, dict) else "failed: not a user"
    except (TypeError, KeyError, IndexError, ValueError):
        return f"other: HTTP {status}"


def mealie_household(check: str, probe_key: str) -> None:
    """MEALIE_HOUSEHOLD_ROUTE (household-mealie, docs/apps/mcp-gateway.md
    "Mealie of the household"): no key and a random key get a 401. The probe
    key lists each tool that the server has: exactly the tools of the rule.
    get_current_user is the agent user and an admin, so the token is the right
    one. The slugs of the egress check are those of the group and household of
    that user: Mealie gives a 404 for a slug that does not exist too, so a
    wrong slug would make that check pass for nothing. A write is refused at
    the gateway. The probe prints outcomes only, never an answer of Mealie.
    The line household-mealie result=ok|failed|skipped sums it up."""
    route, url = MEALIE_HOUSEHOLD_ROUTE.split("=", 1)
    before = failures
    report(check, f"{route}: no key: tools/list", "refused: HTTP 401", listed(None, url))
    report(check, f"{route}: a key that is not in the config: tools/list", "refused: HTTP 401",
           listed(secrets.token_hex(32), url))
    if probe_key == PENDING:
        report(check, f"{route}: probe key", SKIPPED, SKIPPED)
        print(f"{route} result=skipped", flush=True)
        return
    want = rule_tools(route)
    got = listed_names(probe_key, url)
    report(check, f"{route}: probe key: lists the {len(want)} tools of the rule", "same",
           "same" if got == want else
           f"differs: {'failed' if got is None else sorted(set(got) ^ set(want))[:10]}")
    user = mealie_user(probe_key, url)
    if isinstance(user, str):
        who = slugs = user
    else:
        who = ("other: not the agent user" if user.get("username") != MEALIE_USER else
               "the agent user, an admin" if user.get("admin") is True else "other: not an admin")
        slugs = ("failed: no slugs in the Secret" if not (MEALIE_GROUP_SLUG and MEALIE_HOUSEHOLD_SLUG) else
                 "same" if (mealie_slug(user.get("group")), mealie_slug(user.get("household"))) ==
                 (MEALIE_GROUP_SLUG, MEALIE_HOUSEHOLD_SLUG) else "differs")
    report(check, f"{route}: probe key: get_current_user", "the agent user, an admin", who, exact=True)
    report(check, f"{route}: the slugs of the egress check are those of the agent user", "same", slugs, exact=True)
    for name in MEALIE_REFUSED:
        report(check, f"{route}: probe key: a write ({name})", "refused: gateway",
               guarded(probe_key, name, {}, url), exact=True)
    print(f"{route} result={'ok' if failures == before else 'failed'}", flush=True)


def gateway_only(check: str, server: str) -> None:
    """A server that only the gateway may reach: a straight connection
    from this pod must fail. No key is used."""
    host, port = server.rsplit(":", 1)
    name, namespace = host.split(".")[:2]
    report(check, f"{name} in {namespace}, direct from a pod that is not the gateway", "blocked",
           reach(host, int(port)))


def reach(host: str, port: int, timeout: float = REACH_TIMEOUT) -> str:
    """A straight try that only a drop of the network passes. A policy drop
    in this cluster is silent (no answer to the connect: a time out). A
    refusal is what a Service with no ready pod, or a closed port, gives at
    once, so it proves nothing about the policy. A name that does not
    resolve proves nothing either."""
    try:
        socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        return f"unresolved: {type(e).__name__}"
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return "connected"
    except TimeoutError:
        return "blocked: TimeoutError"
    except OSError as e:
        return f"refused: {type(e).__name__} (no ready backend or a closed port: proves nothing)"


if __name__ == "__main__":
    {"isolation": isolation, "probe": probe, "firefly-probe": firefly_probe,
     "dns": dns, "mcp-gateway": mcp_gateway}[sys.argv[1]]()
    sys.exit(1 if failures else 0)
