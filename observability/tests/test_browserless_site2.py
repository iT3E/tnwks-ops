"""The browser of the agents at site 2 (docs/apps/browserless.md, "The move to
site 2"), beside the one of site 1.

- The release is the release of site 1 but for its names, EXTERNAL, the
  worker it prefers and the Service, with the same encrypted Secret.
- Its Service exists on both sites, marked global, and selects a label that
  only the pod of site 2 carries, so a call of a Gateway goes to site 2.
- The names of the two fetch proxies exist at site 2 with no local endpoint,
  so a page leaves through the proxy of its trust domain at site 1. Site 2
  never shares an endpoint of its own under those names.
- The wall is the wall of site 1, and names the cluster of each peer.
- Site 1 gets the global Service only, and the household namespace of site 2
  holds the name of its proxy only.

The rules at site 1 (the agents, the fetch proxies) are in
test_{infra,household}_{native_browser,fetch_proxy}.py.
"""

import copy
import json
import sys
from pathlib import Path

import yaml
from site2_parts import site_docs

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/lockdown"))
import lockdown

APP = ROOT / "kubernetes/apps/ai/playwright-mcp/app"
SITE2 = ROOT / "kubernetes/apps/ai/browserless-site2"
AGENTS = ROOT / "kubernetes/apps/ai/agents"
NAME = "browserless-site2"
GLOBAL = "service.cilium.io/global"
SHARED = "service.cilium.io/shared"
HERE = "${CLUSTER_NAME}"
PEER = "${PEER_CLUSTER_NAME}"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def named(site: str) -> set[tuple[str, str, str]]:
    return {(ns, d["kind"], d["metadata"]["name"]) for ns, d in site_docs(site)}


def test_the_release_is_the_release_of_site_1_but_for_its_names():
    (ours,) = docs(SITE2 / "browser/app/browserless.yaml")
    (theirs,) = docs(APP / "browserless.yaml")
    theirs = copy.deepcopy(theirs)
    theirs["metadata"]["name"] = NAME
    values = theirs["spec"]["values"]
    values["controllers"][NAME] = values["controllers"].pop("browserless")
    app = values["controllers"][NAME]["containers"]["app"]
    assert app["env"]["EXTERNAL"] == "ws://browserless.ai.svc.cluster.local:3000"
    app["env"]["EXTERNAL"] = f"ws://{NAME}.ai.svc.cluster.local:3000"
    mounts = values["persistence"]["tmp"]["advancedMounts"]
    mounts[NAME] = mounts.pop("browserless")
    # The Service is ./service, on both sites.
    del values["service"]
    # A preference only: the pod still starts when that worker is away.
    assert ours["spec"]["values"].pop("defaultPodOptions") == {
        "affinity": {"nodeAffinity": {"preferredDuringSchedulingIgnoredDuringExecution": [
            {"weight": 100, "preference": {"matchExpressions": [
                {"key": "kubernetes.io/hostname", "operator": "In", "values": ["homelab-wsl-02-worker-2"]}]}}]}}}
    assert ours == theirs


def test_the_secret_is_the_encrypted_file_of_site_1_with_the_key_of_site_2():
    app = SITE2 / "browser/app"
    (entry,) = [r for r in docs(app / "kustomization.yaml")[0]["resources"] if ".sops." in r]
    path = (app / entry).resolve()
    assert path == APP / "browserless-secret.sops.yaml"
    assert not list(SITE2.rglob("*.sops.*"))
    assert lockdown.KEYS["wsl-02"]["sops-age-class"] in lockdown.recipients(path.relative_to(ROOT).as_posix())


def test_the_service_is_global_on_both_sites_and_only_site_2_has_the_pod():
    (service,) = docs(SITE2 / "service/app/service.yaml")
    assert service["metadata"]["name"] == NAME
    assert service["metadata"]["annotations"] == {GLOBAL: "true"}
    assert service["spec"]["selector"] == {"app.kubernetes.io/name": NAME}
    assert [(p["port"], p["targetPort"]) for p in service["spec"]["ports"]] == [(3000, 3000)]
    site1, site2 = named("homelab-wsl"), named("homelab-wsl-02")
    assert ("ai", "Service", NAME) in site1 & site2
    assert ("ai", "HelmRelease", NAME) in site2
    # The pod label of a release is the name of the release.
    assert not {kind for _, kind, name in site1 if name == NAME} - {"Service"}
    # Nothing in git at site 1 but this Service and the rules name the label.
    assert ("ai", "HelmRelease", "browserless") in site1 and ("ai", "HelmRelease", "browserless") not in site2


def test_the_names_of_the_fetch_proxies_lead_from_site_2_to_site_1():
    ours = {d["metadata"]["namespace"]: d for d in docs(SITE2 / "fetch-proxies/app/services.yaml")}
    assert set(ours) == {"agents-infra", "agents-household"}
    for namespace, service in ours.items():
        domain = namespace.removeprefix("agents-")
        (theirs,) = [d for d in docs(AGENTS / domain / "fetch-proxy/app/deployment.yaml") if d["kind"] == "Service"]
        assert theirs["metadata"]["annotations"] == {GLOBAL: "true"}, namespace
        assert service["metadata"]["annotations"] == {GLOBAL: "true", SHARED: "false"}, namespace
        assert service["metadata"]["name"] == theirs["metadata"]["name"], namespace
        assert service["spec"] == theirs["spec"], namespace
    # No proxy at site 2: only its name.
    assert {(ns, kind) for ns, kind, name in named("homelab-wsl-02") if name == "fetch-proxy"} == \
        {("agents-infra", "Service"), ("agents-household", "Service")}


def test_the_household_namespace_of_site_2_holds_the_name_of_its_proxy_only():
    found = {(kind, name) for ns, kind, name in named("homelab-wsl-02")
             if ns == "agents-household" or (kind, name) == ("Namespace", "agents-household")}
    assert found == {("Namespace", "agents-household"), ("NetworkPolicy", "default-deny"),
                     ("CiliumNetworkPolicy", "allow-dns"), ("Service", "fetch-proxy")}


def test_the_wall_is_the_wall_of_site_1_with_the_agents_in_the_other_cluster():
    (ours,) = docs(SITE2 / "browser/app/networkpolicy.yaml")
    (theirs,) = docs(APP / "browserless-networkpolicy.yaml")
    assert ours["metadata"] == {"name": NAME}
    assert ours["spec"]["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": NAME}}
    assert set(ours["spec"]) == {"endpointSelector", "ingress", "egress"}

    def peer(namespace, labels, cluster):
        return {"matchLabels": {"io.kubernetes.pod.namespace": namespace, **labels,
                                "io.cilium.k8s.policy.cluster": cluster}}

    agents, kubelet = ours["spec"]["ingress"]
    assert agents["fromEndpoints"] == [
        peer(ns, {"app.kubernetes.io/name": "agent"}, PEER) for ns in ("agents-infra", "agents-household")]
    assert kubelet["fromEntities"] == ["host"]
    proxies, dns = ours["spec"]["egress"]
    assert proxies["toEndpoints"] == [
        peer(ns, {"app.kubernetes.io/name": "fetch-proxy"}, PEER) for ns in ("agents-infra", "agents-household")]
    assert dns["toEndpoints"] == [peer("kube-system", {"k8s-app": "kube-dns"}, HERE)]
    # And with the clusters and the name put back, the rules of site 1.
    back = json.loads(json.dumps(ours["spec"]).replace(PEER, HERE).replace(NAME, "browserless"))
    assert back == theirs["spec"]


def test_site_1_gets_the_global_service_only():
    entries = docs(ROOT / "kubernetes/clusters/wsl/apps/kustomization.yaml")[0]["resources"]
    assert [e for e in entries if NAME in e] == ["../../../apps/ai/browserless-site2/service/ks.yaml"]
    names = {name for _, kind, name in named("homelab-wsl") if kind == "HelmRelease"}
    assert NAME not in names
