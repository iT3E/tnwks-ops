"""The public Gateway: its listeners, and the names that its parts share."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist

EDGE = ROOT / "kubernetes/apps/networking/envoy-gateway"
TUNNEL_HOSTS = ROOT / "infrastructure/terraform/environments/prod/cloudflare/main.tf"
BLACKBOX = ROOT / "kubernetes/apps/monitoring/blackbox-exporter/app/helmrelease.yaml"
TEST = "test"


def docs(folder: str) -> dict[tuple[str, str], dict]:
    out = {}
    for path in sorted((EDGE / folder).glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if doc and "metadata" in doc:
                out[doc["kind"], doc["metadata"]["name"]] = doc
    return out


PUBLIC = docs("public")
GATEWAY = PUBLIC["Gateway", "public"]["spec"]
LISTENERS = {listener["name"]: listener for listener in GATEWAY["listeners"]}


def test_each_host_has_one_listener_for_one_namespace():
    assert len(LISTENERS) == len(GATEWAY["listeners"])
    assert len({listener["hostname"] for listener in LISTENERS.values()}) == len(LISTENERS)
    for name, listener in LISTENERS.items():
        assert (listener["protocol"], listener["port"]) == ("HTTPS", 443), name
        assert "*" not in listener["hostname"], name
        spaces = listener["allowedRoutes"]["namespaces"]
        assert spaces["from"] == "Selector", name
        assert set(spaces["selector"]) == {"matchLabels"}, name
        assert set(spaces["selector"]["matchLabels"]) == {"kubernetes.io/metadata.name"}, name
        assert listener["allowedRoutes"]["kinds"] == [{"kind": "HTTPRoute"}], name


def test_each_public_host_of_the_tunnel_has_a_listener():
    block = re.search(r"tunnel_public_hosts = \[(.*?)\]", TUNNEL_HOSTS.read_text(), re.DOTALL)[1]
    hosts = set(re.findall(r'^\s*"([a-z0-9-]+)",', block, re.MULTILINE))
    assert len(hosts) > 10
    assert hosts <= set(LISTENERS)


def test_the_test_host_is_no_public_host():
    label = LISTENERS[TEST]["hostname"].split(".")[0]
    for path in (TUNNEL_HOSTS, ROOT / "kubernetes/apps/networking/cloudflared/app/configs/config.yaml"):
        assert label not in path.read_text(), path


def test_the_gateway_refuses_and_has_one_policy_of_each_kind():
    for kind in ("SecurityPolicy", "ClientTrafficPolicy", "BackendTrafficPolicy"):
        found = [doc["spec"] for (k, _), doc in PUBLIC.items() if k == kind]
        assert len(found) == 1, kind
        assert [(ref["kind"], ref["name"]) for ref in found[0]["targetRefs"]] == [("Gateway", "public")], kind
    assert PUBLIC["SecurityPolicy", "public"]["spec"]["authorization"] == {"defaultAction": "Deny"}


def test_the_probe_asks_the_test_route_and_passes_on_a_403_only():
    service = PUBLIC["EnvoyProxy", "public"]["spec"]["provider"]["kubernetes"]["envoyService"]
    assert service["type"] == "ClusterIP"
    probe = PUBLIC["Probe", "edge-refusal-public"]["spec"]
    assert probe["targets"]["staticConfig"]["static"] == [f"https://{service['name']}.networking.svc.cluster.local/"]
    module = yaml.safe_load(BLACKBOX.read_text())["spec"]["values"]["config"]["modules"][probe["module"]]["http"]
    host = LISTENERS[TEST]["hostname"]
    assert PUBLIC["HTTPRoute", "edge-test-public"]["spec"]["hostnames"] == [host]
    assert module["headers"] == {"Host": host}
    assert module["tls_config"] == {"server_name": host}
    assert module["valid_status_codes"] == [403]
    assert not module["follow_redirects"]


def test_the_grant_covers_each_certificate_of_another_namespace():
    wanted = {(ref["namespace"], ref["name"]) for listener in LISTENERS.values()
              for ref in listener["tls"]["certificateRefs"] if ref.get("namespace", "networking") != "networking"}
    granted = {(doc["metadata"]["namespace"], to["name"]) for (kind, _), doc in PUBLIC.items()
               if kind == "ReferenceGrant" for to in doc["spec"]["to"]}
    assert wanted == granted


def test_the_controller_leaves_the_crds_alone_and_restarts_on_a_new_config():
    release = docs("controller")["HelmRelease", "envoy-gateway"]["spec"]
    assert release["install"]["crds"] == release["upgrade"]["crds"] == "Skip"
    assert release["values"]["crds"] == {"enabled": False}
    assert release["values"]["deployment"]["annotations"] == {"reloader.stakater.com/auto": "true"}
    assert release["values"]["deployment"]["replicas"] == 2


def test_the_controller_and_its_crds_have_one_chart():
    release = docs("controller")["HelmRelease", "envoy-gateway"]["spec"]
    assert release["chartRef"] == {"kind": "OCIRepository", "name": "envoy-gateway"}
    chart = docs("controller")["OCIRepository", "envoy-gateway"]["spec"]
    crds = docs("crds/app")["OCIRepository", "envoy-gateway-crds"]["spec"]
    assert (chart["url"], chart["ref"]) == (crds["url"], crds["ref"])
    assert chart["ref"].keys() == {"tag", "digest"}


@pytest.mark.skipif(not shutil.which("helm"), reason="helm not installed")
def test_the_chart_makes_the_controller_with_the_settings_of_the_release(tmp_path):
    """The published chart, so a version that renames a value fails here."""
    release = docs("controller")["HelmRelease", "envoy-gateway"]
    name, namespace = release["metadata"]["name"], release["metadata"]["namespace"]
    chart = docs("controller")["OCIRepository", release["spec"]["chartRef"]["name"]]["spec"]
    tag = chart["ref"]["tag"]
    values = tmp_path / "values.yaml"
    values.write_text(yaml.safe_dump(release["spec"]["values"]))

    def helm(*args: str) -> subprocess.CompletedProcess:
        run = subprocess.run(["helm", *args], capture_output=True, text=True, check=False, timeout=180)
        assert run.returncode == 0, run.stderr[-500:]
        return run

    pull = helm("pull", chart["url"], "--version", tag, "--destination", str(tmp_path))
    assert chart["ref"]["digest"] in pull.stdout + pull.stderr
    (package,) = tmp_path.glob("*.tgz")
    run = helm("template", name, str(package), "--namespace", namespace, "--include-crds", "--values", str(values))
    objects = {(o["kind"], o["metadata"]["name"]): o for o in yaml.safe_load_all(run.stdout) if o}
    # The CRDs have an entry of their own. An autoscaler would own the number
    # of pods. The chart makes each of these from a value only.
    assert not {kind for kind, _ in objects} & {
        "CustomResourceDefinition", "HorizontalPodAutoscaler", "MutatingWebhookConfiguration", "PodDisruptionBudget"}

    assert ("Service", name) in objects
    deployment = objects["Deployment", name]
    assert deployment["metadata"]["annotations"]["reloader.stakater.com/auto"] == "true"
    assert deployment["spec"]["replicas"] == 2
    pod = deployment["spec"]["template"]
    labels = {"control-plane": "envoy-gateway", "app.kubernetes.io/instance": name}
    assert labels.items() <= pod["metadata"]["labels"].items()
    (spread,) = pod["spec"]["topologySpreadConstraints"]
    assert spread["labelSelector"]["matchLabels"] == labels
    (container,) = pod["spec"]["containers"]
    assert container["image"].rpartition(":")[2] == tag
    assert container["resources"] == {"requests": {"cpu": "50m", "memory": "128Mi"}, "limits": {"memory": "512Mi"}}

    config = yaml.safe_load(objects["ConfigMap", "envoy-gateway-config"]["data"]["envoy-gateway.yaml"])
    assert config["extensionApis"]["enableLua"] is True
    assert config["gateway"]["controllerName"] == docs("controller")["GatewayClass", "edge"]["spec"]["controllerName"]


def test_site_1_alone_runs_the_controller_and_the_gateway():
    entries = {"flux-system/envoy-gateway", "flux-system/envoy-gateway-public"}
    assert {site: entries & set(classlist.walk(site)) for site in classlist.SITES} == {"wsl": entries, "wsl-02": set()}
