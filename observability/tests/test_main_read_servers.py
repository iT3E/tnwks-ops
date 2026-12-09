"""The read servers of main (kubernetes/apps/ai/agents/main, Design Doc of
effort 0003, section 4.2.6): upstream MCP servers, each in a pod of its own
in agents-main, each behind a route of its own on the central MCP gateway
(kubernetes/apps/ai/mcp-gateway) with the key of the main agent.

The static tests read the files: each route names exactly the kept tools of
the dump of the pinned image, takes the key of the main agent only, and sets
no credential on its target; each pod is restricted and pinned; only the
gateway reaches a server, no other policy lets a pod into it, and both
gateway probes try each server straight each day and pass on a time out
only; and the read account has the role view in each namespace of the
repository but agents-finance and ai.

The container test runs the pinned gateway with the config of the repo (the
hash of the main key swapped for the hash of a test key) and each pinned
server behind a recorder at the name of its Service. It needs Docker:
without it the test is skipped, except in CI, where it fails.
"""

import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from test_ai_inventory import SITE_APPS, resource

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "kubernetes/apps/ai/mcp-gateway"
CONFIG = GATEWAY / "app/config/config.yaml"
PYTHON = "docker.io/library/python:3.13-alpine"

# Each read server: its directory under agents/main, its route, its port,
# the dump of its pinned image and the groups of the dump, and the tools
# that its route keeps (the design, section 4.2.6).
SERVERS = {
    "cluster": {
        "dir": "cluster-mcp", "route": "main-cluster", "port": 8080, "dump": "cluster.json",
        "groups": "core",
        "keep": ["api_resources_list", "events_list", "namespaces_list", "pods_get",
                 "pods_list_in_namespace", "pods_log", "resources_get", "resources_list"],
        # Never kept, whatever the list says.
        "never": ["pods_list", "pods_exec", "pods_run", "pods_delete", "resources_create_or_update",
                  "resources_delete", "resources_scale", "nodes_log", "nodes_stats_summary"],
    },
    "flux": {
        "dir": "flux-mcp", "route": "main-flux", "port": 8080, "dump": "flux.json",
        "groups": "read-only",
        "keep": ["get_kubernetes_api_versions", "get_kubernetes_events", "get_kubernetes_logs",
                 "get_kubernetes_metrics", "get_kubernetes_resources", "read_flux_doc", "search_flux_docs",
                 "trace_kubernetes_resource"],
        # The diff and the tool of the Flux Operator (the dump of the
        # read-only mode), and the writes of the full mode, which the
        # read-only mode does not list.
        "never": ["diff_kubernetes_manifest", "get_flux_instance", "reconcile_flux_resource",
                  "apply_kubernetes_manifest", "delete_kubernetes_resource", "suspend_flux_reconciliation",
                  "resume_flux_reconciliation", "install_flux_instance"],
        "reader": True,
    },
    "terraform": {
        "dir": "terraform-mcp", "route": "main-terraform", "port": 8080, "dump": "terraform.json",
        "groups": "registry",
        "keep": ["get_latest_module_version", "get_latest_provider_version", "get_module_details",
                 "get_policy_details", "get_provider_capabilities", "get_provider_details", "search_modules",
                 "search_policies", "search_provider_docs"],
        # Tools of HCP Terraform, which the server lists only with a token
        # and other toolsets.
        "never": ["list_terraform_orgs", "list_workspaces", "get_workspace_details", "create_run",
                  "search_private_modules", "list_runs", "create_workspace"],
        "reader": False,
    },
    "github": {
        "dir": "github-mcp", "route": "main-github", "port": 8080, "dump": "github.json",
        # The kubelet probes the proxy on a port of its own, with no token.
        "health_port": 8081,
        "groups": "repos,pull_requests,actions,issues,context read-only",
        "keep": ["actions_get", "actions_list", "get_commit", "get_file_contents", "get_job_logs", "get_label",
                 "get_latest_release", "get_release_by_tag", "get_tag", "issue_read", "list_branches",
                 "list_commits", "list_issues", "list_pull_requests", "list_releases", "list_tags",
                 "pull_request_read"],
        # The reads that the design leaves out, and writes of the full mode.
        "never": ["search_code", "search_repositories", "search_issues", "search_pull_requests",
                  "search_commits", "get_me", "get_teams", "get_team_members", "list_repository_collaborators",
                  "list_issue_types", "list_issue_fields", "ui_get", "create_branch", "push_files",
                  "create_or_update_file", "create_pull_request", "merge_pull_request", "actions_run_trigger"],
        # Each call names the ops repository, so the guardrail of the route
        # lets it pass to the tool rule.
        "args": {"owner": "iT3E", "repo": "tnwks-ops"},
        "reader": False,
        # The proxy container takes the requests of the gateway.
        "container": "proxy",
    },
}
# The copies of two read servers at site 2, by the name that the agent gives
# each (test_main_read_servers_site2.py).
SITE2_COPIES = {"cluster": "cluster2", "flux": "flux2"}
# A token of the form of an installation token of the code host, which is
# no token.
FAKE_CODE_HOST_TOKEN = "ghs_readtestnotatoken000000000000000000"
# The namespaces with no binding of the read account (R6): the finance trust
# domain, ai with the log of the MCP gateway, the infra trust domain
# (effort 0007), which takes over these servers (test_infra_servers.py), and
# the household trust domain (effort 0007), with the chats of both adults.
NO_READ = {"agents-finance", "ai", "agents-infra", "agents-household"}


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def kind(path: Path, k: str) -> dict:
    (found,) = [d for d in docs(path) if d["kind"] == k]
    return found


def route(name: str) -> dict:
    (found,) = [r for r in yaml.safe_load(CONFIG.read_text())["routes"] if r["name"] == name]
    return found


def rule_names(name: str) -> list[str]:
    (rule,) = route(name)["policies"]["mcpAuthorization"]["rules"]
    text = rule["allow"]
    body = text[text.index("[") + 1:text.index("]")]
    return [n.strip().strip('"') for n in body.split(",") if n.strip()]


def dump(server: str) -> dict:
    return json.loads((GATEWAY / "tools" / SERVERS[server]["dump"]).read_text())


def main_hash() -> str:
    (key,) = [k for k in route("main-vault")["policies"]["apiKey"]["keys"] if k["metadata"]["client"] == "main"]
    return key["keyHash"]


def peers(rule: dict) -> list[dict]:
    return [p["matchLabels"] for p in rule.get("fromEndpoints", rule.get("toEndpoints", []))]


def ports(rule: dict) -> list[str]:
    return [p["port"] for tp in rule["toPorts"] for p in tp["ports"]]


# The tool rule


@pytest.mark.parametrize("server", SERVERS)
def test_the_route_names_exactly_the_kept_tools(server):
    spec = SERVERS[server]
    names = {t["name"] for t in dump(server)["tools"]}
    assert rule_names(spec["route"]) == sorted(spec["keep"])
    assert set(spec["keep"]) <= names
    assert not set(spec["keep"]) & set(spec["never"])
    (rule,) = route(spec["route"])["policies"]["mcpAuthorization"]["rules"]
    assert set(rule) == {"allow"}
    assert rule["allow"].rstrip().endswith('] && apiKey.client == "main"')


@pytest.mark.parametrize("server", SERVERS)
def test_the_route_takes_the_main_key_only_and_sets_no_credential(server):
    spec = SERVERS[server]
    r = route(spec["route"])
    assert r["matches"] == [{"path": {"pathPrefix": f"/{spec['route']}/"}}]
    assert r["policies"]["apiKey"]["keys"] == [
        {"keyHash": main_hash(), "metadata": {"client": "main", "route": spec["route"]}}]
    assert r["policies"]["timeout"] == {"requestTimeout": "30s"}
    (backend,) = r["backends"]
    assert backend["mcp"]["statefulMode"] == "stateless"
    assert backend["mcp"]["failureMode"] == "failClosed"
    (target,) = backend["mcp"]["targets"]
    assert target["mcp"]["host"] == f"http://{spec['dir']}.agents-main.svc.cluster.local:{spec['port']}/mcp"
    # No backendAuth: the credential of a read server stays in its pod.
    assert target["policies"] == {"http": {"requestTimeout": "30s"}}


def test_no_other_route_names_a_read_server():
    """The route of finance and each other key reach no read server (R6)."""
    hosts = {f"{s['dir']}.agents-main.svc.cluster.local" for s in SERVERS.values()}
    for r in yaml.safe_load(CONFIG.read_text())["routes"]:
        if r["name"] in {s["route"] for s in SERVERS.values()}:
            continue
        for b in r["backends"]:
            for t in b["mcp"]["targets"]:
                assert t["mcp"]["host"].split("//")[1].split(":")[0] not in hosts


# The config of the main agent (the read step: each server in SERVERS is live)


# The pods


@pytest.mark.parametrize("server", SERVERS)
def test_the_gateway_reaches_the_server_by_its_name(server):
    spec = SERVERS[server]
    policy = kind(GATEWAY / "app/networkpolicy.yaml", "CiliumNetworkPolicy")["spec"]
    out = [(p["io.kubernetes.pod.namespace"], p.get("app.kubernetes.io/name"), ports(r))
           for r in policy["egress"] for p in peers(r)]
    assert ("agents-main", spec["dir"], [str(spec["port"])]) in out
    names = [d["matchName"] for r in policy["egress"] for tp in r.get("toPorts", [])
             for d in (tp.get("rules") or {}).get("dns", [])]
    assert f"{spec['dir']}.agents-main.svc.cluster.local" in names


# The reach, proven each day: both gateway probes (main and finance) try each
# read server straight and need a time out: a policy drop in this cluster is
# silent, while a Service with no ready pod refuses at once, which proves
# nothing. The probe of finance is a pod of
# another namespace; the probe of main is a pod of the agent's namespace that
# is not the gateway, as the agent pod is. The policy of the server names the
# gateway only (above) and no other policy lets anything into the server
# (below), so the agent pod meets the rule that the probe of main meets.

CHECKS = ROOT / "kubernetes/apps/ai/agents/checks/app/scripts/platform_checks.py"
POLICY_SELECTORS = {"CiliumNetworkPolicy": "endpointSelector",
                    "CiliumClusterwideNetworkPolicy": "endpointSelector", "NetworkPolicy": "podSelector"}


def service(server: str) -> str:
    spec = SERVERS[server]
    return f"{spec['dir']}.agents-main.svc.cluster.local:{spec['port']}"


def probe_container(path: Path) -> dict:
    cron = kind(path, "CronJob")
    (found,) = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    return found


def selects(selector: dict | None, labels: dict) -> bool:
    """Whether a pod selector (Kubernetes or Cilium) selects a pod with these
    labels. The cluster label of Cilium is taken as a match."""
    if selector is None:
        return False

    def key(k: str) -> str:
        source, _, rest = k.partition(":")
        return rest if rest and source in {"k8s", "any"} else k
    for k, v in (selector.get("matchLabels") or {}).items():
        if key(k) != "io.cilium.k8s.policy.cluster" and labels.get(key(k)) != v:
            return False
    for e in selector.get("matchExpressions") or []:
        k, op, values = key(e["key"]), e["operator"], e.get("values", [])
        if ((op == "In" and labels.get(k) not in values) or (op == "NotIn" and labels.get(k) in values)
                or (op == "Exists" and k not in labels) or (op == "DoesNotExist" and k in labels)):
            return False
    return True


def test_the_selector_reading_is_right():
    labels = {"app.kubernetes.io/name": "cluster-mcp", "agents.home.arpa/dns": "own"}
    assert selects({}, labels)
    assert selects({"matchLabels": {"k8s:app.kubernetes.io/name": "cluster-mcp"}}, labels)
    assert not selects({"matchLabels": {"app.kubernetes.io/name": "agent"}}, labels)
    assert not selects({"matchExpressions": [{"key": "agents.home.arpa/dns", "operator": "DoesNotExist"}]}, labels)
    assert selects({"matchExpressions": [{"key": "x", "operator": "NotIn", "values": ["y"]}]}, labels)
    assert not selects(None, labels)


def load_checks(monkeypatch, servers: str):
    monkeypatch.setenv("OWN_NAMESPACE", "agents-main")
    monkeypatch.setenv("TRUST_DOMAIN_NAMESPACES", "agents-main")
    monkeypatch.setenv("GATEWAY_ONLY_SERVERS", servers)
    for name in ("MCP_GATEWAY_URL", "VAULT_GATEWAY_URL", "OTHER_VAULT_GATEWAY_URL"):
        monkeypatch.delenv(name, raising=False)
    spec = importlib.util.spec_from_file_location("platform_checks_reach", CHECKS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(("connect", "ok", "got"), [
    ("timeout", True, "blocked: TimeoutError"),
    ("refused", False, "refused: ConnectionRefusedError (no ready backend or a closed port: proves nothing)"),
    ("answer", False, "connected"),
    ("no name", False, "unresolved: gaierror"),
])
def test_the_try_passes_on_a_time_out_only(monkeypatch, capsys, connect, ok, got):
    """A time out passes: a policy drop is silent. A refusal fails, since a
    server that is down or rolling refuses at once; an answer fails; a name
    that does not resolve fails, so a server that is gone does not pass."""
    checks = load_checks(monkeypatch, ",".join(service(s) for s in SERVERS))

    def getaddrinfo(host, port, *args, **kwargs):
        if connect == "no name":
            raise checks.socket.gaierror(-2, "Name or service not known")
        return [(2, 1, 6, "", ("192.0.2.1", port))]

    class Answer:
        def close(self):
            pass

    def create_connection(address, timeout=None):
        if connect == "refused":
            raise ConnectionRefusedError(111, "Connection refused")
        if connect == "timeout":
            raise TimeoutError("timed out")
        return Answer()
    monkeypatch.setattr(checks.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(checks.socket, "create_connection", create_connection)
    checks.mcp_gateway()
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [line["target"] for line in lines] == [
        f"{s['dir']} in agents-main, direct from a pod that is not the gateway" for s in SERVERS.values()]
    assert {(line["ok"], line["got"]) for line in lines} == {(ok, got)}
    assert checks.failures == (0 if ok else len(SERVERS))


# The cluster server and the read rights


def test_the_code_host_route_takes_the_ops_repository_only():
    """The repository of the guardrail is the repository that Flux reads."""
    sync = (ROOT / "kubernetes/clusters/wsl/flux-system/gotk-sync.yaml").read_text()
    owner, repo = sync.split("github.com/")[1].split()[0].split("/")
    (processor,) = route("main-github")["policies"]["mcpGuardrails"]["processors"]
    assert processor["kind"] == "expression" and processor["methods"] == {"tools/call": "request"}
    assert f"mcp.params.arguments.owner == '{owner}'" in processor["condition"]
    assert f"mcp.params.arguments.repo == '{repo}'" in processor["condition"]
    assert processor["condition"].startswith("!(") and processor["reject"]
    assert SERVERS["github"]["args"] == {"owner": owner, "repo": repo}


def namespaces_of_the_cluster() -> set[str]:
    """Each namespace that Flux applies on the cluster of site 1, where the
    agents run: the walk of the app list of that cluster, as
    test_ai_inventory.py walks it. The app tree also holds namespaces of
    another cluster, which this one does not have."""
    entries = yaml.safe_load((SITE_APPS / "kustomization.yaml").read_text())["resources"]
    return {doc["metadata"]["name"] for entry in entries for _, doc in resource((SITE_APPS / entry).resolve())
            if doc.get("kind") == "Namespace" and doc.get("apiVersion") == "v1"}


def manifests(*kinds: str):
    """Each Kubernetes document of the given kinds under kubernetes/, with its
    path. A file that is not a manifest (the config of an app) is skipped."""
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        if path.name.endswith(".sops.yaml"):
            continue
        text = path.read_text()
        if not any(f"kind: {k}" in text for k in kinds):
            continue
        for doc in yaml.safe_load_all(text):
            if isinstance(doc, dict) and doc.get("kind") in kinds:
                doc["__path"] = path
                yield doc


def readers() -> list[dict]:
    return [{"kind": "ServiceAccount", "name": s["dir"], "namespace": "agents-main"}
            for s in SERVERS.values() if s.get("reader", s["dir"] == "cluster-mcp")]


# The container test

# Calls of a client of the main key through the gateway: the tool list, and
# the outcome of each call. A refusal of the gateway is a 400 with the
# JSON-RPC error "unknown resource" (agentgateway 1.7.0); a call that it
# sends on gets an answer of the server.
CLIENT = r'''
import json, sys, urllib.request, urllib.error
url, key, calls, extra = sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), json.loads(sys.argv[4])
def post(method, params, headers):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "Authorization": "Bearer " + key, **headers}
    r = urllib.request.Request(url, method="POST", headers=h,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode())
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            status, raw = resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode(errors="replace")
    ev = [l[5:].strip() for l in raw.splitlines() if l.startswith("data:")]
    try:
        return status, json.loads(ev[-1] if ev else raw)
    except ValueError:
        return status, raw[:200]
out = {}
status, body = post("tools/list", {}, extra)
out["list"] = sorted(t["name"] for t in body["result"]["tools"]) if status == 200 else status
for name, args in calls:
    status, body = post("tools/call", {"name": name, "arguments": args}, extra)
    error = body.get("error") if isinstance(body, dict) else None
    if status == 400 and error and error.get("message") == "unknown resource":
        out[name] = "refused: gateway"
    elif status == 200 and isinstance(body, dict) and body.get("result", {}).get("isError") and \
            " ".join(c.get("text", "") for c in body["result"].get("content", [])).endswith("the ops repository only"):
        out[name] = "refused: guardrail"
    elif status == 200 and isinstance(body, dict) and "result" in body:
        out[name] = "reached"
    else:
        out[name] = f"other: {status}"
print(json.dumps(out))
'''

# Headers and paths that a client sets, which must not reach a server: the
# mode headers of the code host server among them.
CLIENT_HEADERS = {"Cookie": "session=read-test-header", "X-Api-Key": "read-test-header",
                  "X-MCP-Readonly": "false", "X-MCP-Tools": "read-test-header",
                  "X-MCP-Toolsets": "all", "X-MCP-Insiders": "true",
                  "X-Forwarded-For": "192.0.2.1", "Tfe-Token": "read-test-header"}
UPSTREAM_HEADERS = {"accept", "content-type", "content-length", "host",
                    "mcp-method", "mcp-name", "mcp-protocol-version", "mcp-session-id"}


def fake_account(work: Path) -> Path:
    """The files of a service account in a pod, with a token that is no
    token, for each server."""
    sa = work / "sa"
    if not sa.exists():
        sa.mkdir()
        (sa / "token").write_text("read-test-not-a-token")
        (sa / "namespace").write_text("agents-main")
        (sa / "ca.crt").write_text("")
        for p in sa.iterdir():
            p.chmod(0o644)
        sa.chmod(0o755)
    return sa


# What the proxy sends on: the path and whether a bearer came with it.
PROXY_SEEN = r'''
import http.server, json
class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        with open("/rec/proxy-seen.jsonl", "a") as f:
            f.write(json.dumps({"path": self.path,
                                "bearer": (self.headers.get("Authorization") or "").startswith("Bearer ")}) + "\n")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")
    do_GET = do_POST
    def log_message(self, *args):
        pass
http.server.ThreadingHTTPServer(("0.0.0.0", 8082), Handler).serve_forever()
'''


def url(server: str, site2: bool = False) -> str:
    return f"http://mcp-gateway.ai.svc.cluster.local:3000/{SERVERS[server]['route']}{'-site2' if site2 else ''}/mcp"


# Each request of the client below: the method, the URL, and the status and
# the paths that the recorder behind the proxy saw, as JSON.
PROXY_CLIENT = r'''
import json, sys, time, urllib.error, urllib.request
out = []
for method, url in json.loads(sys.argv[1]):
    for i in range(30):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method=method, data=b"{}" if method == "POST" else None,
                                                               headers={"Content-Type": "application/json"}), timeout=5) as r:
                status = r.status
            break
        except urllib.error.HTTPError as e:
            status = e.code
            break
        except OSError:
            time.sleep(1)
    else:
        status = "no answer"
    out.append([method, url, status])
print(json.dumps(out))
'''


