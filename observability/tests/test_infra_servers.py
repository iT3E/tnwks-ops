"""The infra tool servers in agents-infra (Design Doc of effort 0007 in
tnwks-coe, sections 4.1.5 and 4.3.1).

The servers of agents-main move to the infra trust domain as they are: the
same images, args, configs, accounts, limits and policies, with the names of
infra (the namespace agents-infra, the routes infra-*). Until main runs no
pod, both sets run, and the deep checks of each server stay in
test_main_read_servers.py, test_main_read_servers_site2.py and
test_main_host_server.py, on the files of main. This file holds each folder
of infra to its folder of main, so a change of one without the other fails:

- each folder renders to the objects of its folder of main, with each
  agents-main and main-<route> of that render set to agents-infra and
  infra-<route>, and each Flux Kustomization is its one of main the same way;
  a SOPS Secret compares by its names and keys (the host server of infra
  holds the values of the host server of main, moved by a SOPS step); the
  host server of infra also ships its audit line (test_infra_host_audit.py),
  and those parts come out of its render before the compare;
- the read accounts of infra have the role view in each namespace but
  agents-finance, agents-household, agents-main and ai at site 1, and but
  ai, security, photo-archive and agents-main at site 2, the list of the namespaces, and
  nothing else (OQ-023 of effort 0007), and the cluster server of infra
  the read of ciliumnetworkpolicies in the same namespaces, with no read
  of ciliumclusterwidenetworkpolicies, and the read of the Gateway API
  objects in the same namespaces, and of the cluster-scoped gatewayclasses;
- in ai the read accounts have the role view, and the cluster server the
  read of ciliumnetworkpolicies, from ai-read.yaml (owner decision
  2026-12-04), not from rbac.yaml, so the patch right does not follow;
- site 1 lists the folders of site 1 and the global Services, and only
  site 2 lists the copies of site 2 and their read rights.

The render needs kustomize (or kubectl): without it the render tests are
skipped, except in CI, where they fail.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from site2_parts import namespaces_of_site_2, site_docs
from test_agent_rollout import kustomize
from test_main_read_servers import namespaces_of_the_cluster

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
INFRA = AGENTS / "infra"

# Each folder of infra that is a folder of main with the names of infra.
FOLDERS = ["sandbox-gateway", "cluster-mcp", "flux-mcp", "terraform-mcp", "site2/services", "site2/cluster-mcp",
           "site2/flux-mcp", "host-mcp"]
# The token job of infra has the App of infra and a second token for the
# write guard (test_infra_github_token.py), and the code host server of
# infra has the writes behind the write guard (test_write_guard.py), so only
# their Flux entries are the entries of main.
FLUX_ONLY = ["github-token", "github-mcp"]
# The folders with read rights of their own, with the namespaces that get
# no binding: at site 1 the data of finance and of the household, the log of
# the MCP gateway, and the test run of main (its agent log can hold chat
# content); at site 2 the same, and security, the home of the security
# platform there, read by security-read.yaml with no patch right, photo-archive (its AWS sessions and Drive token), and
# agents-lab, read by lab-read.yaml with no patch right.
READ_ACCESS = {
    "read-access": ({"agents-finance", "agents-household", "agents-main", "ai"}, namespaces_of_the_cluster,
                    ["cluster-mcp", "flux-mcp"], "agents-infra-read"),
    "site2/read-access": ({"ai", "security", "photo-archive", "agents-main", "agents-household", "agents-lab"},
                          namespaces_of_site_2,
                          ["cluster-mcp-site2", "flux-mcp-site2"], "agents-infra-read-site2"),
}
ROUTES = r"\bmain-(cluster|flux|terraform|github|host)"


def as_infra(text: str) -> str:
    """The text of main with the names of infra."""
    text = text.replace("agents-main", "agents-infra").replace("/agents/main/", "/agents/infra/")
    return re.sub(ROUTES, r"infra-\1", text)


def without_hash(text: str) -> str:
    """A generated name with the hash of its content taken out: a config of
    infra has comments of its own, and the token script of infra names its
    own Flux owner."""
    return re.sub(r"(-config|-script)-[a-z0-9]{10}\b", r"\1-HASH", text)


def render(path: Path) -> list[dict]:
    result = subprocess.run([*kustomize(), "--load-restrictor=LoadRestrictionsNone", str(path)],
                            capture_output=True, text=True, check=True)
    return [d for d in yaml.safe_load_all(result.stdout) if d]


def without_comment_data(docs: list[dict]) -> list[dict]:
    """The objects, with each line of a ConfigMap that is a comment taken
    out: the comments of a config of infra name infra."""
    out = json.loads(json.dumps(docs))
    for d in out:
        # A SOPS Secret: its keys, not its sealed values.
        if d["kind"] == "Secret" and "sops" in d:
            d["stringData"] = sorted(d["stringData"])
            del d["sops"]
        if d["kind"] == "ConfigMap":
            d["data"] = {k: "\n".join(x for x in v.splitlines() if not x.lstrip().startswith("#"))
                         for k, v in d["data"].items()}
    return out


# The servers of infra that run in write mode (test_infra_flux_writes.py):
# the same objects as main, but --read-only.
WRITE_MODE = {"flux-mcp", "site2/flux-mcp"}
# The host server of infra ships its audit line to Loki and main's does not
# yet (test_infra_host_audit.py): the same pod as main, plus the label and
# the annotation of the platform agent, the container audit and the flag
# --auditEntropyScan of the server.
AUDIT_SHIP = {"host-mcp"}


def without_audit_shipping(docs: list[dict]) -> list[dict]:
    """The objects of infra with the parts that ship the audit line taken
    out, each of them asserted first."""
    out = json.loads(json.dumps(docs))
    (d,) = [d for d in out if d["kind"] == "Deployment"]
    meta = d["spec"]["template"]["metadata"]
    assert meta["labels"].pop("logs.home.arpa/ship") == "true"
    assert meta["annotations"].pop("vector.dev/exclude-containers") == "files,server,proxy"
    if not meta["annotations"]:
        del meta["annotations"]
    spec = d["spec"]["template"]["spec"]
    assert [c["name"] for c in spec["containers"]] == ["server", "proxy", "audit"]
    spec["containers"] = [c for c in spec["containers"] if c["name"] != "audit"]
    (server,) = [c for c in spec["containers"] if c["name"] == "server"]
    assert server["args"].count("--auditEntropyScan") == 1
    server["args"] = [a for a in server["args"] if a != "--auditEntropyScan"]
    return out


@pytest.mark.parametrize("folder", list(READ_ACCESS))
def test_the_read_accounts_have_view_in_each_namespace_but_those_with_data_of_others(folder):
    """A namespace that comes later fails here until a PR adds its binding
    or names it in READ_ACCESS."""
    no_read, namespaces, accounts, binding_name = READ_ACCESS[folder]
    docs = [d for d in yaml.safe_load_all((INFRA / folder / "app/rbac.yaml").read_text()) if d]
    readers = [{"kind": "ServiceAccount", "name": a, "namespace": "agents-infra"} for a in accounts]
    bindings = [d for d in docs if d["kind"] == "RoleBinding"]
    bound = [b["metadata"]["namespace"] for b in bindings]
    assert len(bound) == len(set(bound))
    assert namespaces() - set(bound) == no_read & namespaces()
    assert set(bound) <= namespaces()
    assert not set(bound) & no_read
    for b in bindings:
        assert b["metadata"]["name"] == binding_name
        assert b["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "view"}
        assert b["subjects"] == readers
    (role,) = [d for d in docs if d["kind"] == "ClusterRole"]
    assert role["rules"] == [{"apiGroups": [""], "resources": ["namespaces"], "verbs": ["get", "list", "watch"]}]
    (binding,) = [d for d in docs if d["kind"] == "ClusterRoleBinding"]
    assert binding["roleRef"]["name"] == role["metadata"]["name"]
    assert binding["subjects"] == readers
    assert {d["kind"] for d in docs} == {"ClusterRole", "ClusterRoleBinding", "RoleBinding"}


AI_READ = {"read-access": ("agents-infra-read-ai", "agents-infra-read-cilium-policies"),
           "site2/read-access": ("agents-infra-read-ai-site2", "agents-infra-read-cilium-policies-site2")}


@pytest.mark.parametrize("folder", READ_ACCESS)
def test_the_read_accounts_have_view_in_ai_and_no_more(folder):
    """ai is read in full (owner decision 2026-12-04): the role view for both
    read accounts and the Cilium read for the cluster server, by two
    RoleBindings in ai, in a file of its own. rbac.yaml binds no view in ai,
    so the patch right of flux-operate.yaml, which follows rbac.yaml, does
    not reach ai."""
    _, _, accounts, _ = READ_ACCESS[folder]
    view_name, cilium_role = AI_READ[folder]
    docs = [d for d in yaml.safe_load_all((INFRA / folder / "app/ai-read.yaml").read_text()) if d]
    readers = [{"kind": "ServiceAccount", "name": a, "namespace": "agents-infra"} for a in accounts]
    cluster_server = [r for r in readers if r["name"].startswith("cluster-mcp")]
    assert [d["kind"] for d in docs] == ["RoleBinding", "RoleBinding"]
    view, cilium = docs
    assert view["metadata"] == {"name": view_name, "namespace": "ai"}
    assert view["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "view"}
    assert view["subjects"] == readers
    assert cilium["metadata"] == {"name": cilium_role, "namespace": "ai"}
    assert cilium["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": cilium_role}
    assert cilium["subjects"] == cluster_server
    rbac = [d for d in yaml.safe_load_all((INFRA / folder / "app/rbac.yaml").read_text()) if d]
    assert "ai" not in {d["metadata"].get("namespace") for d in rbac}
    kustomization = yaml.safe_load((INFRA / folder / "app/kustomization.yaml").read_text())
    assert "./ai-read.yaml" in kustomization["resources"]


def test_the_read_accounts_have_view_in_agents_household_and_no_more():
    """agents-household is read in full at site 1 (owner decision 2026-12-04,
    as ai): the role view for both read accounts and the Cilium read for the
    cluster server, by two RoleBindings in agents-household, in a file of its
    own. rbac.yaml binds no view there, so the patch right of
    flux-operate.yaml, which follows rbac.yaml, does not reach it. At site
    2 agents-household holds one Service only (browserless-site2), and no
    view is bound there, so no file there."""
    _, _, accounts, _ = READ_ACCESS["read-access"]
    docs = [d for d in yaml.safe_load_all((INFRA / "read-access/app/household-read.yaml").read_text()) if d]
    readers = [{"kind": "ServiceAccount", "name": a, "namespace": "agents-infra"} for a in accounts]
    cluster_server = [r for r in readers if r["name"].startswith("cluster-mcp")]
    assert [d["kind"] for d in docs] == ["RoleBinding", "RoleBinding"]
    view, cilium = docs
    assert view["metadata"] == {"name": "agents-infra-read-household", "namespace": "agents-household"}
    assert view["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "view"}
    assert view["subjects"] == readers
    role = "agents-infra-read-cilium-policies"
    assert cilium["metadata"] == {"name": role, "namespace": "agents-household"}
    assert cilium["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": role}
    assert cilium["subjects"] == cluster_server
    rbac = [d for d in yaml.safe_load_all((INFRA / "read-access/app/rbac.yaml").read_text()) if d]
    assert "agents-household" not in {d["metadata"].get("namespace") for d in rbac}
    kustomization = yaml.safe_load((INFRA / "read-access/app/kustomization.yaml").read_text())
    assert "./household-read.yaml" in kustomization["resources"]
    assert not (INFRA / "site2/read-access/app/household-read.yaml").exists()


@pytest.mark.parametrize("folder", READ_ACCESS)
def test_the_cluster_server_reads_cilium_policies_where_it_has_view(folder):
    """The read of ciliumnetworkpolicies (cilium-policies.yaml): the cluster
    server only, in exactly the namespaces of its role view, so never in a
    namespace that is left out; no cluster-wide binding; and no read of the
    cluster-scoped ciliumclusterwidenetworkpolicies, which can name the pods
    of a namespace that is left out."""
    no_read, namespaces, accounts, _ = READ_ACCESS[folder]
    view = [d for d in yaml.safe_load_all((INFRA / folder / "app/rbac.yaml").read_text()) if d]
    view_namespaces = {d["metadata"]["namespace"] for d in view if d["kind"] == "RoleBinding"}
    docs = [d for d in yaml.safe_load_all((INFRA / folder / "app/cilium-policies.yaml").read_text()) if d]
    assert {d["kind"] for d in docs} == {"ClusterRole", "RoleBinding"}
    (role,) = [d for d in docs if d["kind"] == "ClusterRole"]
    assert role["rules"] == [{"apiGroups": ["cilium.io"], "resources": ["ciliumnetworkpolicies"],
                              "verbs": ["get", "list", "watch"]}]
    bindings = [d for d in docs if d["kind"] == "RoleBinding"]
    bound = [b["metadata"]["namespace"] for b in bindings]
    assert len(bound) == len(set(bound))
    assert set(bound) == view_namespaces
    assert not set(bound) & no_read
    assert set(bound) <= namespaces()
    cluster_server = [a for a in accounts if a.startswith("cluster-mcp")]
    assert len(cluster_server) == 1
    for b in bindings:
        assert b["metadata"]["name"] == role["metadata"]["name"]
        assert b["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole",
                                "name": role["metadata"]["name"]}
        assert b["subjects"] == [{"kind": "ServiceAccount", "name": cluster_server[0], "namespace": "agents-infra"}]
    kustomization = yaml.safe_load((INFRA / folder / "app/kustomization.yaml").read_text())
    assert "./cilium-policies.yaml" in kustomization["resources"]


# The kinds of gateway-api.yaml that live in a namespace.
GATEWAY_API_RULES = [
    {"apiGroups": ["gateway.networking.k8s.io"],
     "resources": ["backendtlspolicies", "gateways", "httproutes", "referencegrants"],
     "verbs": ["get", "list", "watch"]},
    {"apiGroups": ["gateway.envoyproxy.io"],
     "resources": ["backendtrafficpolicies", "clienttrafficpolicies", "envoyextensionpolicies", "envoyproxies",
                   "httproutefilters", "securitypolicies"],
     "verbs": ["get", "list", "watch"]},
]


def check_gateway_api_read(folder: str, docs: list[dict]) -> None:
    no_read, _, accounts, _ = READ_ACCESS[folder]
    suffix = "-site2" if folder.startswith("site2/") else ""
    role, classes = f"agents-infra-read-gateway-api{suffix}", f"agents-infra-read-gatewayclasses{suffix}"
    view = [d for d in yaml.safe_load_all((INFRA / folder / "app/rbac.yaml").read_text()) if d]
    view_namespaces = sorted(d["metadata"]["namespace"] for d in view if d["kind"] == "RoleBinding")
    assert {d["kind"] for d in docs} == {"ClusterRole", "ClusterRoleBinding", "RoleBinding"}
    # The metadata is the name only: a label could add the rules to the role view.
    assert [(d["metadata"], d["rules"]) for d in docs if d["kind"] == "ClusterRole"] == [
        ({"name": role}, GATEWAY_API_RULES),
        ({"name": classes}, [{"apiGroups": ["gateway.networking.k8s.io"], "resources": ["gatewayclasses"],
                              "verbs": ["get", "list", "watch"]}])]
    assert not any("aggregationRule" in d for d in docs)
    bindings = [d for d in docs if d["kind"] == "RoleBinding"]
    bound = sorted(b["metadata"]["namespace"] for b in bindings)
    assert bound == view_namespaces
    assert not set(bound) & no_read
    (cluster_wide,) = [d for d in docs if d["kind"] == "ClusterRoleBinding"]
    (cluster_server,) = [a for a in accounts if a.startswith("cluster-mcp")]
    for b, name in [*((b, role) for b in bindings), (cluster_wide, classes)]:
        assert b["metadata"]["name"] == name
        assert b["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": name}
        assert b["subjects"] == [{"kind": "ServiceAccount", "name": cluster_server, "namespace": "agents-infra"}]


def gateway_api_read(folder: str) -> list[dict]:
    return [d for d in yaml.safe_load_all((INFRA / folder / "app/gateway-api.yaml").read_text()) if d]


@pytest.mark.parametrize("folder", READ_ACCESS)
def test_the_cluster_server_reads_gateway_api_objects_where_it_has_view(folder):
    """The read of the Gateway API objects (gateway-api.yaml): the cluster
    server only, in exactly the namespaces of its role view, with no write
    and no wildcard. Only gatewayclasses, which is cluster scoped, has a
    cluster-wide binding."""
    check_gateway_api_read(folder, gateway_api_read(folder))
    kustomization = yaml.safe_load((INFRA / folder / "app/kustomization.yaml").read_text())
    assert "./gateway-api.yaml" in kustomization["resources"]


def first(docs: list[dict], kind: str) -> dict:
    return next(d for d in docs if d["kind"] == kind)


@pytest.mark.parametrize("fault", [
    lambda docs: first(docs, "ClusterRole")["rules"][0]["verbs"].append("patch"),
    lambda docs: first(docs, "ClusterRole")["rules"][1].update(resources=["*"]),
    lambda docs: first(docs, "ClusterRole")["metadata"].update(
        labels={"rbac.authorization.k8s.io/aggregate-to-view": "true"}),
    lambda docs: first(docs, "ClusterRoleBinding")["roleRef"].update(name=docs[0]["metadata"]["name"]),
    lambda docs: first(docs, "RoleBinding")["metadata"].update(namespace="ai"),
    lambda docs: docs.remove(first(docs, "RoleBinding")),
    lambda docs: first(docs, "RoleBinding")["subjects"].append(
        {"kind": "ServiceAccount", "name": "flux-mcp", "namespace": "agents-infra"}),
], ids=["a write verb", "each resource", "in the role view", "cluster-wide", "a namespace that is left out",
        "a namespace less", "the Flux server too"])
@pytest.mark.parametrize("folder", READ_ACCESS)
def test_the_gateway_api_check_finds_a_fault(folder, fault):
    docs = gateway_api_read(folder)
    fault(docs)
    with pytest.raises(AssertionError):
        check_gateway_api_read(folder, docs)


# The API group of the Cilium kinds, and the wildcard group.
CILIUM_GROUPS = frozenset({"cilium.io", "*"})


def test_no_role_of_infra_reads_cluster_wide_cilium_policies():
    for path in INFRA.rglob("*.yaml"):
        if path.name.endswith(".sops.yaml"):
            continue
        for d in yaml.safe_load_all(path.read_text()):
            if isinstance(d, dict) and d.get("kind") in {"ClusterRole", "Role"}:
                for rule in d.get("rules") or []:
                    assert "ciliumclusterwidenetworkpolicies" not in rule.get("resources", []), path
                    groups = set(rule.get("apiGroups", []))
                    assert groups.isdisjoint(CILIUM_GROUPS) or "*" not in rule.get("resources", []), path


def test_no_other_binding_names_a_read_account_of_infra():
    accounts = {a for _, _, names, _ in READ_ACCESS.values() for a in names}
    own = {INFRA / f / "app" / name for f in READ_ACCESS
           for name in ("rbac.yaml", "flux-operate.yaml", "cilium-policies.yaml", "gateway-api.yaml", "ai-read.yaml",
                        "household-read.yaml", "sandboxes.yaml", "lab-read.yaml",
                        "security-read.yaml")}
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        if path in own or path.name.endswith(".sops.yaml") or "Binding" not in path.read_text():
            continue
        for d in yaml.safe_load_all(path.read_text()):
            if isinstance(d, dict) and d.get("kind") in {"RoleBinding", "ClusterRoleBinding"}:
                for s in d.get("subjects") or []:
                    assert not (s.get("namespace") == "agents-infra" and s.get("name") in accounts), path



def test_the_sandbox_read_is_get_list_watch_for_cluster_mcp_in_two_namespaces():
    """sandboxes.yaml: the role view holds no agents.x-k8s.io kind, so the
    cluster server reads the sandboxes by a role of its own, in agents-infra
    and agents-workflows only, with no write and no other kind."""
    app = INFRA / "read-access/app"
    docs = [d for d in yaml.safe_load_all((app / "sandboxes.yaml").read_text()) if d]
    assert {d["kind"] for d in docs} == {"ClusterRole", "RoleBinding"}
    (role,) = [d for d in docs if d["kind"] == "ClusterRole"]
    assert role["metadata"]["name"] == "agents-infra-read-sandboxes"
    assert role["rules"] == [{"apiGroups": ["agents.x-k8s.io"], "resources": ["sandboxes"],
                              "verbs": ["get", "list", "watch"]}]
    bindings = [d for d in docs if d["kind"] == "RoleBinding"]
    assert sorted(b["metadata"]["namespace"] for b in bindings) == ["agents-infra", "agents-workflows"]
    for b in bindings:
        assert b["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole",
                                "name": "agents-infra-read-sandboxes"}
        assert b["subjects"] == [{"kind": "ServiceAccount", "name": "cluster-mcp", "namespace": "agents-infra"}]
    assert "./sandboxes.yaml" in yaml.safe_load((app / "kustomization.yaml").read_text())["resources"]
    assert not (INFRA / "site2/read-access/app/sandboxes.yaml").exists()

def test_each_site_lists_its_own_parts():
    """The walk of each app list, with each Flux entry followed."""
    site1 = {(ns, d["kind"], d["metadata"]["name"]) for ns, d in site_docs("homelab-wsl")}
    site2 = {(ns, d["kind"], d["metadata"]["name"]) for ns, d in site_docs("homelab-wsl-02")}
    for name in ("cluster-mcp", "flux-mcp", "terraform-mcp", "host-mcp", "github-mcp", "grafana-mcp"):
        assert ("agents-infra", "Deployment", name) in site1, name
        assert ("agents-infra", "Deployment", name) not in site2, name
    assert ("agents-infra", "HelmRelease", "openshell") in site1
    assert ("agents-infra", "HelmRelease", "openshell") not in site2
    for name in ("cluster-mcp-site2", "flux-mcp-site2"):
        assert ("agents-infra", "Deployment", name) in site2, name
        assert ("agents-infra", "Deployment", name) not in site1, name
        # The global Service, on both sites.
        assert ("agents-infra", "Service", name) in site1 and ("agents-infra", "Service", name) in site2
    assert ("", "ClusterRole", "agents-infra-read-namespaces-site2") in site2
    assert ("", "ClusterRole", "agents-infra-read-namespaces-site2") not in site1
    assert ("", "ClusterRole", "agents-infra-read-namespaces") not in site2
    assert ("", "Namespace", "agents-infra") in site1 and ("", "Namespace", "agents-infra") in site2


def test_the_read_accounts_have_view_in_agents_lab_and_no_patch():
    """agents-lab, the lab at site 2 (docs/apps/agent-platform.md, "The lab"):
    the role view for both read servers and the Cilium read for the cluster
    server, in lab-read.yaml, and no binding in rbac.yaml, so the patch right
    of flux-operate.yaml, which follows rbac.yaml, does not reach it. Site 1
    has no agents-lab namespace, so no file there."""
    _, namespaces, accounts, _ = READ_ACCESS["site2/read-access"]
    assert "agents-lab" in namespaces()
    app = INFRA / "site2/read-access/app"
    docs = [d for d in yaml.safe_load_all((app / "lab-read.yaml").read_text()) if d]
    readers = [{"kind": "ServiceAccount", "name": a, "namespace": "agents-infra"} for a in accounts]
    assert {d["kind"] for d in docs} == {"RoleBinding"}
    view, cilium = docs
    assert view["metadata"] == {"name": "agents-infra-read-lab-site2", "namespace": "agents-lab"}
    assert view["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "view"}
    assert view["subjects"] == readers
    role = "agents-infra-read-cilium-policies-site2"
    assert cilium["metadata"] == {"name": role, "namespace": "agents-lab"}
    assert cilium["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": role}
    assert cilium["subjects"] == [readers[0]]
    for name in ("rbac.yaml", "flux-operate.yaml", "cilium-policies.yaml"):
        assert "agents-lab" not in {d["metadata"].get("namespace")
                                    for d in yaml.safe_load_all((app / name).read_text()) if d}, name
    assert "./lab-read.yaml" in yaml.safe_load((app / "kustomization.yaml").read_text())["resources"]
    assert not (INFRA / "read-access/app/lab-read.yaml").exists()


def test_the_read_accounts_have_view_in_security_and_no_patch():
    """security, the home of the security platform at site 2 (owner decision
    2026-12-25): the role view for both read servers and the Cilium read for
    the cluster server, in security-read.yaml, and no binding in rbac.yaml, so
    the patch right of flux-operate.yaml does not reach it."""
    _, namespaces, accounts, _ = READ_ACCESS["site2/read-access"]
    assert "security" in namespaces()
    app = INFRA / "site2/read-access/app"
    docs = [d for d in yaml.safe_load_all((app / "security-read.yaml").read_text()) if d]
    readers = [{"kind": "ServiceAccount", "name": a, "namespace": "agents-infra"} for a in accounts]
    assert {d["kind"] for d in docs} == {"RoleBinding"}
    view, cilium = docs
    assert view["metadata"] == {"name": "agents-infra-read-security-site2", "namespace": "security"}
    assert view["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "view"}
    assert view["subjects"] == readers
    role = "agents-infra-read-cilium-policies-site2"
    assert cilium["metadata"] == {"name": role, "namespace": "security"}
    assert cilium["roleRef"] == {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": role}
    assert cilium["subjects"] == [readers[0]]
    for name in ("rbac.yaml", "flux-operate.yaml", "cilium-policies.yaml"):
        assert "security" not in {d["metadata"].get("namespace")
                                  for d in yaml.safe_load_all((app / name).read_text()) if d}
    assert "./security-read.yaml" in yaml.safe_load((app / "kustomization.yaml").read_text())["resources"]
