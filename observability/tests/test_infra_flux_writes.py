"""The Flux operations of the infra agent (Design Doc of effort 0007 in
tnwks-coe, section 4.2.8, "The patch guard"; docs/apps/agent-platform.md).

The Flux server of infra at each site runs in write mode. Its route at the
MCP gateway (infra-flux, infra-flux-site2) names the reads of main and four
writes by exact name: the reconcile, the suspend, the resume and the patch.
The patch guard of each route admits patch_kubernetes_resource only as the
restart of a Deployment, StatefulSet or DaemonSet. The account of each server
has patch, and no other write verb, on the Flux kinds and on those
workloads, in the namespaces that its read rights bind, and nowhere else.
Each write asks the owner in the approval plugin of infra.

- The static tests: the args, the dump, the tool rule, the guard, the agent
  config, and an `auth can-i` of the rendered bindings of git for each
  account, verb, kind and namespace.
- In CI only (Docker): the dump against the pinned image in write mode;
  the pinned gateway with the config of git and a fake Flux server that
  records each call (eight refused patches and the left-out namespaces,
  each refused by the guard and never sent on, and one restart that is);
  and the approval plugin of the agent image on the config of git.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
import uuid
from functools import cache
from pathlib import Path

import pytest
import yaml
from site2_parts import namespaces_of_site_2
from test_main_read_servers import namespaces_of_the_cluster

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
GATEWAY = ROOT / "kubernetes/apps/ai/mcp-gateway"
GATEWAY_CONFIG = GATEWAY / "app/config/config.yaml"
DUMP = GATEWAY / "tools/flux-write.json"
AGENT = INFRA / "agent"

WRITES = ["patch_kubernetes_resource", "reconcile_flux_resource", "resume_flux_reconciliation",
          "suspend_flux_reconciliation"]
# The tools of the write mode that no route of infra names.
NEVER = ["apply_kubernetes_manifest", "delete_kubernetes_resource", "diff_kubernetes_manifest", "get_flux_instance",
         "get_kubeconfig_contexts", "install_flux_instance", "set_kubeconfig_context"]
ARGS = ["serve", "--transport", "http", "--port", "8080", "--mask-secrets=true"]
# Each site: its route, its server folder, its account, its read rights and
# the namespaces that they leave out (test_infra_servers.py READ_ACCESS),
# and the names of the agent's server.
SITES = {
    "infra-flux": {"server": INFRA / "flux-mcp", "main": "main-flux", "account": "flux-mcp",
                   "access": INFRA / "read-access/app", "role": "agents-infra-flux-operate",
                   "left_out": {"agents-finance", "agents-household", "agents-main", "ai"},
                   "namespaces": namespaces_of_the_cluster, "agent": "flux"},
    "infra-flux-site2": {"server": INFRA / "site2/flux-mcp", "main": "main-flux", "account": "flux-mcp-site2",
                         "access": INFRA / "site2/read-access/app", "role": "agents-infra-flux-operate-site2",
                         "left_out": {"ai", "security", "photo-archive", "agents-main", "agents-household"},
                         "namespaces": namespaces_of_site_2, "agent": "flux2"},
}
# The design names these four for each route; site 2 adds its own.
DESIGN_LEFT_OUT = {"agents-household", "agents-finance", "ai", "agents-main"}
FLUX_KINDS = [("kustomize.toolkit.fluxcd.io", "kustomizations"), ("helm.toolkit.fluxcd.io", "helmreleases"),
              ("source.toolkit.fluxcd.io", "gitrepositories"), ("source.toolkit.fluxcd.io", "helmcharts"),
              ("source.toolkit.fluxcd.io", "helmrepositories"), ("source.toolkit.fluxcd.io", "ocirepositories")]
WORKLOADS = [("apps", "deployments"), ("apps", "statefulsets"), ("apps", "daemonsets")]


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if isinstance(d, dict)]


def container(site: str) -> dict:
    dep = next(d for d in docs(SITES[site]["server"] / "app/deployment.yaml") if d["kind"] == "Deployment")
    (c,) = dep["spec"]["template"]["spec"]["containers"]
    return c


def gateway() -> dict:
    return yaml.safe_load(GATEWAY_CONFIG.read_text())


def route(name: str) -> dict:
    (r,) = [r for r in gateway()["routes"] if r["name"] == name]
    return r


def rule_list(name: str) -> list[str]:
    allow = route(name)["policies"]["mcpAuthorization"]["rules"][0]["allow"]
    (names,) = re.findall(r"mcp\.tool\.name in \[(.*?)\]", allow, re.DOTALL)
    return re.findall(r'"([^"]+)"', names)


def condition(name: str) -> str:
    (p,) = route(name)["policies"]["mcpGuardrails"]["processors"]
    return p["condition"]


def dump() -> dict:
    return json.loads(DUMP.read_text())


# --- The servers, the dump and the routes


def test_the_dump_is_of_the_pinned_image_in_write_mode():
    data = dump()
    assert data["image"] == container("infra-flux")["image"]
    assert data["groups"] == "write"
    names = [t["name"] for t in data["tools"]]
    assert names == sorted(set(names))
    read_only = {t["name"] for t in json.loads((GATEWAY / "tools/flux.json").read_text())["tools"]}
    assert read_only < set(names)
    # In a pod the server lists no kubeconfig tool (in-cluster mode).
    assert set(WRITES) | set(NEVER) - {"get_kubeconfig_contexts", "set_kubeconfig_context"} <= set(names)
    assert not {"get_kubeconfig_contexts", "set_kubeconfig_context"} & set(names)


@pytest.mark.parametrize("site", SITES)
def test_the_route_names_the_reads_of_main_and_the_four_writes(site):
    assert rule_list(site) == sorted(rule_list(SITES[site]["main"]) + WRITES)
    assert set(rule_list(site)) <= {t["name"] for t in dump()["tools"]}
    assert not set(rule_list(site)) & set(NEVER)
    allow = " ".join(route(site)["policies"]["mcpAuthorization"]["rules"][0]["allow"].split())
    assert allow.endswith('] && ( apiKey.client == "infra" || '
                          '(apiKey.client == "infra-probe" && mcp.methodName == "tools/list") )')


@pytest.mark.parametrize("site", SITES)
def test_the_patch_guard_is_on_the_route_and_names_each_left_out_namespace(site):
    (p,) = route(site)["policies"]["mcpGuardrails"]["processors"]
    assert p["kind"] == "expression"
    assert p["methods"] == {"tools/call": "request"}
    assert p["reject"] == f"{site}: only the restart of a Deployment, StatefulSet or DaemonSet"
    text = p["condition"]
    assert text.startswith("mcp.params.name == 'patch_kubernetes_resource' &&")
    (listed,) = re.findall(r"!\(a\.namespace in \[(.*?)\]\)", text)
    names = set(re.findall(r"'([^']+)'", listed))
    assert names >= SITES[site]["left_out"] | DESIGN_LEFT_OUT
    for part in ("a.apiVersion == 'apps/v1'", "a.kind in ['Deployment', 'StatefulSet', 'DaemonSet']",
                 "(!has(a.type) || a.type in ['merge', 'strategic'])", "!has(a.subresource)",
                 "json(a.patch).with(p,", "size(p) == 1", "size(p.spec.template.metadata.annotations) == 1",
                 "annotations['kubectl.kubernetes.io/restartedAt']"):
        assert part in text, part
    # One guard text for both sites, but the list of namespaces.
    other = next(s for s in SITES if s != site)
    assert re.sub(r"\[('[a-z0-9-]+'(, )?)+\]\)", "LIST)", text) == \
        re.sub(r"\[('[a-z0-9-]+'(, )?)+\]\)", "LIST)", condition(other))


def test_the_routes_of_main_have_no_write():
    for name in ("main-flux", "main-flux-site2"):
        assert not set(rule_list(name)) & set(WRITES)


# --- The rights: an `auth can-i` of the bindings of git


@cache
def roles() -> dict:
    """Each Role and ClusterRole of git, by (kind, namespace, name)."""
    out = {}
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        if path.name.endswith(".sops.yaml") or "Role" not in path.read_text():
            continue
        for d in docs(path):
            if d.get("kind") in {"Role", "ClusterRole"}:
                out[(d["kind"], d["metadata"].get("namespace", ""), d["metadata"]["name"])] = d.get("rules") or []
    return out


@cache
def bindings(account: str) -> list[dict]:
    """Each binding of git that names the account."""
    out = []
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        if path.name.endswith(".sops.yaml") or "Binding" not in path.read_text():
            continue
        for d in docs(path):
            if d.get("kind") in {"RoleBinding", "ClusterRoleBinding"} and any(
                    s.get("kind") == "ServiceAccount" and s.get("name") == account
                    and s.get("namespace") == "agents-infra" for s in d.get("subjects") or []):
                out.append({**d, "__path": str(path.relative_to(ROOT))})
    return out


def can_i(account: str, verb: str, group: str, resource: str, namespace: str) -> bool:
    """The RBAC rule of Kubernetes, on the bindings of git. The aggregated
    role view of Kubernetes, which git does not hold, gives no write verb."""
    defined = roles()
    for b in bindings(account):
        if b["kind"] == "RoleBinding" and b["metadata"]["namespace"] != namespace:
            continue
        ref = b["roleRef"]
        if ref["kind"] == "ClusterRole" and ref["name"] == "view":
            continue
        key = (ref["kind"], b["metadata"].get("namespace", "") if ref["kind"] == "Role" else "", ref["name"])
        assert key in defined, (b["__path"], ref)
        for rule in defined[key]:
            if (group in rule.get("apiGroups", []) or "*" in rule.get("apiGroups", [])) and \
                    (resource in rule.get("resources", []) or "*" in rule.get("resources", [])) and \
                    (verb in rule.get("verbs", []) or "*" in rule.get("verbs", [])):
                return True
    return False


@pytest.mark.parametrize("site", SITES)
def test_the_server_may_patch_only_in_the_namespaces_that_its_reads_bind(site):
    spec = SITES[site]
    account = spec["account"]
    read = [d["metadata"]["namespace"] for d in docs(spec["access"] / "rbac.yaml") if d["kind"] == "RoleBinding"]
    operate = [d for d in docs(spec["access"] / "flux-operate.yaml")]
    bound = [d["metadata"]["namespace"] for d in operate if d["kind"] == "RoleBinding"]
    assert bound == read
    assert not set(bound) & spec["left_out"]
    for namespace in sorted(spec["namespaces"]() | spec["left_out"]):
        allowed = namespace in bound
        for group, resource in FLUX_KINDS + WORKLOADS:
            assert can_i(account, "patch", group, resource, namespace) is allowed, (namespace, resource)
            for verb in ("create", "update", "delete", "deletecollection"):
                assert not can_i(account, verb, group, resource, namespace), (namespace, resource, verb)
        for group, resource in (("", "secrets"), ("", "pods"), ("", "pods/exec"), ("", "configmaps"),
                                ("apps", "deployments/scale"), ("rbac.authorization.k8s.io", "rolebindings"),
                                ("gateway.networking.k8s.io", "gateways"), ("gateway.networking.k8s.io", "httproutes"),
                                ("gateway.envoyproxy.io", "securitypolicies")):
            for verb in ("get", "create", "update", "patch", "delete"):
                assert not can_i(account, verb, group, resource, namespace), (namespace, resource, verb)


@pytest.mark.parametrize("site", SITES)
def test_no_cluster_binding_gives_the_server_a_write(site):
    spec = SITES[site]
    for b in bindings(spec["account"]):
        if b["kind"] == "ClusterRoleBinding":
            rules = roles()[("ClusterRole", "", b["roleRef"]["name"])]
            assert {v for r in rules for v in r["verbs"]} <= {"get", "list", "watch"}, b["__path"]
    (role,) = [d for d in docs(spec["access"] / "flux-operate.yaml") if d["kind"] == "ClusterRole"]
    assert role["metadata"]["name"] == spec["role"]
    assert {v for r in role["rules"] for v in r["verbs"]} == {"patch"}
    for d in docs(spec["access"] / "flux-operate.yaml"):
        if d["kind"] == "RoleBinding":
            assert d["metadata"]["name"] == spec["role"]
            assert d["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole",
                                    "name": spec["role"]}
            assert d["subjects"] == [{"kind": "ServiceAccount", "name": spec["account"],
                                      "namespace": "agents-infra"}]


def test_the_cluster_servers_get_no_patch():
    for account in ("cluster-mcp", "cluster-mcp-site2"):
        for namespace in namespaces_of_the_cluster() | namespaces_of_site_2():
            for group, resource in FLUX_KINDS + WORKLOADS:
                assert not can_i(account, "patch", group, resource, namespace), (account, namespace)


@pytest.mark.parametrize("site", SITES)
def test_each_left_out_namespace_is_refused_by_the_rights_and_by_the_guard(site):
    """The two stops, each on its own: no binding gives patch there, and the
    guard text names it. The lab test sends a restart there through the
    pinned gateway."""
    spec = SITES[site]
    (listed,) = re.findall(r"!\(a\.namespace in \[(.*?)\]\)", condition(site))
    in_guard = set(re.findall(r"'([^']+)'", listed))
    for namespace in spec["left_out"]:
        assert namespace in in_guard
        for group, resource in FLUX_KINDS + WORKLOADS:
            assert not can_i(spec["account"], "patch", group, resource, namespace)


def test_the_operate_rights_are_listed_with_the_read_rights():
    for site, spec in SITES.items():
        k = yaml.safe_load((spec["access"] / "kustomization.yaml").read_text())
        # agents-household is read at site 1 only (site 2 has no such namespace),
        # and so are the sandboxes (sandboxes.yaml).
        reads = (["./ai-read.yaml", "./household-read.yaml", "./sandboxes.yaml"] if site == "infra-flux"
                 else ["./ai-read.yaml", "./lab-read.yaml", "./security-read.yaml"])
        assert k["resources"] == ["./rbac.yaml", "./cilium-policies.yaml", "./gateway-api.yaml",
                                  "./flux-operate.yaml", *reads], site


# --- The agent


def agent_config() -> dict:
    return json.loads((AGENT / "config/openclaw.json").read_text())


def test_the_agent_lists_the_writes_and_asks_for_each():
    c = agent_config()
    prompt = c["plugins"]["entries"]["host-approval"]["config"]["promptTools"]
    (entry,) = c["agents"]["entries"].values()
    for site, spec in SITES.items():
        server = c["mcp"]["servers"][spec["agent"]]
        assert server["url"].endswith(f"/{site}/mcp")
        assert server["toolFilter"]["include"] == rule_list(site)
        for w in WRITES:
            assert f"{spec['agent']}__{w}" in prompt
            assert f"{spec['agent']}__{w}" in entry["tools"]["alsoAllow"]
    assert prompt == sorted(prompt)


# --- In CI only (Docker)


def docker():
    from test_write_guard import docker as guard_docker
    return guard_docker()


def test_the_pinned_image_in_write_mode_lists_the_tools_of_the_dump():
    """The server with the args of its pod, in-cluster, and an API server
    that does not answer: tools/list needs none. On a new image this fails
    and prints the new dump."""
    tool = docker()
    from test_main_read_servers import fake_account
    from test_mcp_gateway import probe_python
    from test_write_guard import lab_run
    work = Path(subprocess.run(["mktemp", "-d"], capture_output=True, text=True, check=True).stdout.strip())
    work.chmod(0o755)
    sa = fake_account(work)
    tag = uuid.uuid4().hex[:8]
    net, server = f"fluxw-{tag}", f"fluxw-server-{tag}"
    lister = (
        "import json, sys, time, urllib.request\n"
        "def post(m, p, i):\n"
        "    r = urllib.request.Request('http://flux-upstream:8080/mcp', method='POST', headers={\n"
        "        'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'},\n"
        "        data=json.dumps({'jsonrpc': '2.0', 'id': i, 'method': m, 'params': p}).encode())\n"
        "    with urllib.request.urlopen(r, timeout=30) as resp:\n"
        "        raw = resp.read().decode()\n"
        "    ev = [x[5:].strip() for x in raw.splitlines() if x.startswith('data:')]\n"
        "    return json.loads(ev[-1] if ev else raw)\n"
        "for _ in range(60):\n"
        "    try:\n"
        "        body = post('tools/list', {}, 1); break\n"
        "    except Exception:\n"
        "        time.sleep(1)\n"
        "print(json.dumps(sorted(body['result']['tools'], key=lambda t: t['name'])))\n")
    try:
        lab_run([tool, "network", "create", "--internal", net])
        c = container("infra-flux")
        lab_run([tool, "run", "-d", "--name", server, "--network", net, "--network-alias", "flux-upstream",
                 "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--user", "65532",
                 "-e", "HOME=/tmp", "-e", "KUBERNETES_SERVICE_HOST=192.0.2.10", "-e", "KUBERNETES_SERVICE_PORT=443",
                 "-v", f"{sa}:/var/run/secrets/kubernetes.io/serviceaccount:ro", c["image"], *c["args"]])
        out = lab_run([tool, "run", "--rm", "--network", net, "--read-only", "--cap-drop", "ALL", "--user", "65534",
                       probe_python(), "python3", "-I", "-c", lister])
        tools = json.loads(out.stdout.strip().splitlines()[-1])
    finally:
        subprocess.run([tool, "container", "remove", "-f", server], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)
    got = {"groups": "write", "image": container("infra-flux")["image"], "tools": tools}
    if not DUMP.exists() or got != dump():
        print("FLUX-WRITE-DUMP-BEGIN")
        print(json.dumps(got, indent=1, sort_keys=True))
        print("FLUX-WRITE-DUMP-END")
    assert DUMP.exists() and got == dump()


FAKE_FLUX = r'''
import http.server, json, sys
TOOLS = json.loads(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def answer(self, code, obj=None):
        body = b"" if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        self.answer(405)
    def do_DELETE(self):
        self.answer(405)
    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        method = msg.get("method")
        if method == "tools/call":
            with open("/rec/flux.jsonl", "a") as f:
                f.write(json.dumps({"host": self.headers.get("Host"), "tool": msg["params"]["name"],
                                    "arguments": msg["params"].get("arguments")}) + "\n")
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"],
                                     "result": {"content": [{"type": "text", "text": "done"}]}})
        if "id" not in msg:
            return self.answer(202)
        if method == "initialize":
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {
                "protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-flux", "version": "0"}}})
        if method == "tools/list":
            return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": [
                {"name": t, "description": t, "inputSchema": {"type": "object"}} for t in TOOLS]}})
        return self.answer(200, {"jsonrpc": "2.0", "id": msg["id"], "result": {}})
http.server.ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
'''

CLIENT = r'''
import json, sys, urllib.request, urllib.error
key, cases = sys.argv[1], json.loads(sys.argv[2])
out = {}
for name, (route, body) in cases.items():
    req = urllib.request.Request(f"http://mcp-gateway.ai.svc.cluster.local:3000/{route}/mcp", method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out[name] = [r.status, r.read().decode()[:2000]]
    except urllib.error.HTTPError as e:
        out[name] = [e.code, e.read().decode(errors="replace")[:2000]]
print(json.dumps(out))
'''

RESTART = json.dumps({"spec": {"template": {"metadata": {"annotations": {
    "kubectl.kubernetes.io/restartedAt": "2026-12-01T09:00:00Z"}}}}})


def patch(**over) -> dict:
    args = {"apiVersion": "apps/v1", "kind": "Deployment", "name": "app", "namespace": "selfhosted",
            "patch": RESTART, "overwrite": True}
    args.update(over)
    return {k: v for k, v in args.items() if v is not None}


# The eight refusals of the design, and more of the same rule.
REFUSED = {
    "yaml": patch(patch="spec:\n  template:\n    metadata:\n      annotations:\n"
                        "        kubectl.kubernetes.io/restartedAt: '2026-12-01T09:00:00Z'\n"),
    "json-patch-list": patch(type="json", patch=json.dumps([{
        "op": "add", "path": "/spec/template/metadata/annotations/kubectl.kubernetes.io~1restartedAt",
        "value": "2026-12-01T09:00:00Z"}])),
    "second-annotation": patch(patch=json.dumps({"spec": {"template": {"metadata": {"annotations": {
        "kubectl.kubernetes.io/restartedAt": "2026-12-01T09:00:00Z", "other": "x"}}}}})),
    "second-key-under-spec": patch(patch=json.dumps({"spec": {"replicas": 0, "template": {"metadata": {
        "annotations": {"kubectl.kubernetes.io/restartedAt": "2026-12-01T09:00:00Z"}}}}})),
    "flux-kind": patch(apiVersion="kustomize.toolkit.fluxcd.io/v1", kind="Kustomization", namespace="flux-system"),
    "secret": patch(apiVersion="v1", kind="Secret"),
    "subresource-status": patch(subresource="status"),
    "no-namespace": patch(namespace=None),
    # More of the same rule.
    "image-change": patch(patch=json.dumps({"spec": {"template": {"spec": {"containers": [
        {"name": "app", "image": "x"}]}}}})),
    "a-number": patch(patch=json.dumps({"spec": {"template": {"metadata": {"annotations": {
        "kubectl.kubernetes.io/restartedAt": 5}}}}})),
    "empty-type": patch(type=""),
    "a-pod": patch(apiVersion="v1", kind="Pod"),
    "metadata-of-the-object": patch(patch=json.dumps({"metadata": {"annotations": {"x": "y"}}})),
    "duplicate-key": patch(patch='{"spec": {"template": {"metadata": {"annotations": {'
                                 '"kubectl.kubernetes.io/restartedAt": "now"}}}}, "spec": {"replicas": 0}}'),
}
PASSES = {
    "restart": patch(),
    "restart-strategic-dry-run": patch(kind="StatefulSet", type="strategic", dry_run=True),
}


def call(name: str, arguments: dict, i: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


@pytest.fixture(scope="module")
def flux_lab(tmp_path_factory):
    tool = docker()
    from test_mcp_gateway import client_hashes, gateway_image, probe_python
    from test_write_guard import lab_run
    work = tmp_path_factory.mktemp("flux-lab")
    work.chmod(0o755)
    rec = work / "rec"
    rec.mkdir()
    rec.chmod(0o777)
    for name, text in (("flux.py", FAKE_FLUX), ("client.py", CLIENT)):
        (work / name).write_text(text)
        (work / name).chmod(0o644)
    text = GATEWAY_CONFIG.read_text()
    key = f"test-infra-{uuid.uuid4().hex}"
    text = text.replace(client_hashes(text)["infra"], "sha256:" + hashlib.sha256(key.encode()).hexdigest())
    (work / "config.yaml").write_text(text)
    (work / "config.yaml").chmod(0o644)
    tag = uuid.uuid4().hex[:8]
    front, back = f"fluxlab-front-{tag}", f"fluxlab-back-{tag}"
    names = {n: f"fluxlab-{n}-{tag}" for n in ("flux", "flux2", "gateway")}
    python = probe_python()
    try:
        for net in (front, back):
            lab_run([tool, "network", "create", "--internal", net])
        for n, alias, site in (("flux", "flux-mcp.agents-infra.svc.cluster.local", "infra-flux"),
                               ("flux2", "flux-mcp-site2.agents-infra.svc.cluster.local", "infra-flux-site2")):
            lab_run([tool, "run", "-d", "--name", names[n], "--network", back, "--network-alias", alias,
                     "--read-only", "--cap-drop", "ALL", "--user", "65534", "-v", f"{work}/flux.py:/flux.py:ro",
                     "-v", f"{rec}:/rec", python, "python3", "-I", "/flux.py", json.dumps(rule_list(site))])
        lab_run([tool, "create", "--name", names["gateway"], "--network", back, "--read-only", "--tmpfs", "/tmp",
                 "--cap-drop", "ALL", "--user", "65532", "-v", f"{work}/config.yaml:/config/config.yaml:ro",
                 gateway_image(), "-f", "/config/config.yaml"])
        lab_run([tool, "network", "connect", "--alias", "mcp-gateway.ai.svc.cluster.local", front, names["gateway"]])
        lab_run([tool, "start", names["gateway"]])

        def client(cases: dict) -> dict:
            out = lab_run([tool, "run", "--rm", "--network", front, "--read-only", "--cap-drop", "ALL",
                           "--user", "65534", "-v", f"{work}/client.py:/client.py:ro", python, "python3", "-I",
                           "/client.py", key, json.dumps(cases)])
            return json.loads(out.stdout)

        ready = {"list": ["infra-flux", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}]}
        for _ in range(60):
            if client(ready)["list"][0] == 200:
                break
            time.sleep(2)
        yield {"client": client, "rec": rec}
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        for net in (front, back):
            subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def recorded(rec: Path) -> list[dict]:
    path = rec / "flux.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


@pytest.mark.parametrize("site", SITES)
def test_the_lab_admits_the_restart_and_refuses_each_other_patch(flux_lab, site):
    lab = flux_lab
    before = len(recorded(lab["rec"]))
    cases = {f"refused:{k}": [site, call("patch_kubernetes_resource", v)] for k, v in REFUSED.items()}
    for namespace in sorted(SITES[site]["left_out"] | DESIGN_LEFT_OUT):
        cases[f"left-out:{namespace}"] = [site, call("patch_kubernetes_resource", patch(namespace=namespace))]
    cases.update({f"pass:{k}": [site, call("patch_kubernetes_resource", v)] for k, v in PASSES.items()})
    cases["pass:suspend"] = [site, call("suspend_flux_reconciliation", {
        "kind": "Kustomization", "name": "app", "namespace": "flux-system"})]
    cases["pass:reconcile"] = [site, call("reconcile_flux_resource", {
        "kind": "HelmRelease", "name": "app", "namespace": "selfhosted", "with_source": True})]
    cases["refused:apply"] = [site, call("apply_kubernetes_manifest", {"yaml_content": "kind: Namespace"})]
    cases["refused:delete"] = [site, call("delete_kubernetes_resource", {
        "apiVersion": "v1", "kind": "Pod", "name": "app", "namespace": "selfhosted"})]
    got = lab["client"](cases)
    calls = recorded(lab["rec"])[before:]
    reached = [(c["tool"], json.dumps(c["arguments"], sort_keys=True)) for c in calls]
    want = [(cases[k][1]["params"]["name"], json.dumps(cases[k][1]["params"]["arguments"], sort_keys=True))
            for k in cases if k.startswith("pass:")]
    assert reached == want, (reached, got)
    assert len([k for k in cases if k.startswith("refused:") and k not in ("refused:apply", "refused:delete")]) \
        >= 8
    for name, (status, body) in got.items():
        if name.startswith("pass:"):
            assert status == 200 and "done" in body, (name, status, body)
        elif name in ("refused:apply", "refused:delete"):
            assert status in (400, 403) or "unknown" in body, (name, status, body)
        else:
            # The reject of the guard (a tool result with isError and its
            # message), or an error of its condition (a field that is not
            # there, a YAML patch: a JSON-RPC error): both refuse.
            doc = json.loads(next((x[5:] for x in body.splitlines() if x.startswith("data:")), body))
            rejected = doc.get("result", {}).get("isError") is True and doc["result"]["content"][0]["text"] == \
                f"{site}: only the restart of a Deployment, StatefulSet or DaemonSet"
            failed = doc.get("error", {}).get("message") == "guardrail check failed"
            assert status == 200 and (rejected or failed), (name, status, body)
    # Each server gets the calls of its own route only.
    host = "flux-mcp-site2" if site.endswith("site2") else "flux-mcp."
    assert all(host in (c["host"] or "") for c in calls), calls


PLUGIN_TOOLS = [f"{SITES[s]['agent']}__{w}" for s in SITES for w in WRITES]


def test_each_flux_write_asks_the_owner_and_fails_closed_in_any_other_turn():
    tool = docker()
    from test_write_guard import ASK_TURNS, PLUGIN_DECIDE, REFUSED_TURNS
    dep = next(d for d in docs(AGENT / "app/deployment.yaml") if d["kind"] == "Deployment")
    (agent,) = [c for c in dep["spec"]["template"]["spec"]["containers"] if c["name"] == "agent"]
    reads = ["flux__get_kubernetes_resources", "flux2__trace_kubernetes_resource"]
    result = subprocess.run([tool, "run", "--rm", "--network", "none", "-v", f"{AGENT / 'config'}:/cfg:ro",
                             "--entrypoint", "node", agent["image"], "--input-type=module", "-e", PLUGIN_DECIDE,
                             json.dumps(PLUGIN_TOOLS + reads)], capture_output=True, text=True, timeout=300,
                            check=False)
    assert result.returncode == 0, result.stderr[-3000:]
    got = json.loads(result.stdout.strip().splitlines()[-1])
    assert "error" not in got, got
    for t in PLUGIN_TOOLS:
        for turn in ASK_TURNS:
            assert got[f"{t} | {turn}"] == "asks", (t, turn)
        for other in REFUSED_TURNS:
            assert got[f"{t} | {other}"] == "refused", (t, other)
    for t in reads:
        assert {v for k, v in got.items() if k.startswith(f"{t} |")} == {"pass"}, t


def test_the_admission_policy_holds_the_patch_right_of_each_site():
    """The policy infra-flux-mcp-fields limits the fields that the patch verb
    of the two accounts reaches: it names each account and each kind of the
    roles, so a kind or an account that a role gets later needs it too."""
    app = ROOT / "kubernetes/apps/flux-system/admission/app"
    found = {d["kind"]: d for d in docs(app / "infra-flux-mcp.yaml")}
    policy, binding = found["ValidatingAdmissionPolicy"]["spec"], found["ValidatingAdmissionPolicyBinding"]["spec"]
    assert "- ./infra-flux-mcp.yaml" in (app / "kustomization.yaml").read_text()
    assert policy["failurePolicy"] == "Fail"
    assert binding == {"policyName": "infra-flux-mcp-fields", "validationActions": ["Deny", "Audit"]}
    rules = policy["matchConstraints"]["resourceRules"]
    assert all(r["operations"] == ["UPDATE"] and r["apiVersions"] == ["*"] for r in rules)
    covered = {(g, r) for rule in rules for g in rule["apiGroups"] for r in rule["resources"]}
    accounts, kinds = set(), set()
    for spec in SITES.values():
        for d in docs(spec["access"] / "flux-operate.yaml"):
            for rule in d.get("rules", []):
                assert rule["verbs"] == ["patch"]
                kinds |= {(g, r) for g in rule["apiGroups"] for r in rule["resources"]}
            accounts |= {f"system:serviceaccount:{s['namespace']}:{s['name']}" for s in d.get("subjects", [])}
    assert kinds == covered
    (condition,) = policy["matchConditions"]
    assert set(re.findall(r"'([^']+)'", condition["expression"])) == accounts
