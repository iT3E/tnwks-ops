"""The parts of a route of the Gateway API (kubernetes/components/edge-route).

Each part is built with kustomize on a made-up route, and compared with the
whole rule that it must give. Then each route folder of git is built: one
route, one rule part, the public part last, and the shared headers on each
rule. No message names a host.
"""

import importlib.util
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PARTS = ROOT / "kubernetes/components/edge-route"
LAB = ROOT / "kubernetes/apps/ai/agents/lab/edge-lab/app/scripts/objects.py"
ADMISSION = ROOT / "kubernetes/apps/networking/envoy-gateway/admission/policy.yaml"
RULES = ("open", "closed", "signed-in", "group")
# The routes of the internal Gateway have test_edge_internal_route_parts.py.
FOLDERS = sorted(p.parent for p in (ROOT / "kubernetes/apps").rglob("routes/*/kustomization.yaml")
                 if "edge-route/public" in p.read_text(encoding="utf-8"))
LABEL, GROUP = "edge.home.arpa/gateway", "edge.home.arpa/group"
ADDRESS = "%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%"
HEADERS = {"X-Real-IP": ADDRESS, "X-Forwarded-For": ADDRESS, "X-Forwarded-Host": "%REQ(:authority)%"}
TARGET = [{"group": "gateway.networking.k8s.io", "kind": "HTTPRoute", "name": "sample"}]


def build(folder):
    tool = next((t for t in (["kustomize", "build"], ["kubectl", "kustomize"]) if shutil.which(t[0])), None)
    if tool is None:
        if os.environ.get("CI"):
            pytest.fail("kustomize or kubectl is needed to build the parts")
        pytest.skip("kustomize not installed")
    return subprocess.run([*tool, "--load-restrictor=LoadRestrictionsNone", str(folder)],
                          capture_output=True, text=True, timeout=60, check=False)


def objects(folder):
    out = build(folder)
    assert out.returncode == 0, out.stderr.strip().splitlines()[-1:]
    docs = [d for d in yaml.safe_load_all(out.stdout) if d]
    kinds = [d["kind"] for d in docs]
    assert len(kinds) == len(set(kinds)), kinds
    return dict(zip(kinds, docs, strict=True))


def sample(tmp_path, *parts, notes=None, filters=True):
    rule = {"matches": [{"path": {"type": "PathPrefix", "value": "/"}}], "backendRefs": [{"name": "app", "port": 80}]}
    if filters:
        rule["filters"] = []
    route = {"apiVersion": "gateway.networking.k8s.io/v1", "kind": "HTTPRoute",
             "metadata": {"name": "sample", "annotations": notes or {}}, "spec": {"rules": [rule]}}
    here = tmp_path.resolve()
    (here / "route.yaml").write_text(yaml.safe_dump(route), encoding="utf-8")
    (here / "kustomization.yaml").write_text(yaml.safe_dump({
        "resources": ["route.yaml"], "components": [os.path.relpath(PARTS / p, here) for p in parts]}), encoding="utf-8")
    return here


def check(path):
    return {"targetRefs": TARGET, "extAuth": {
        "http": {"backendRefs": [{"group": "", "kind": "Service", "name": "oauth2-proxy", "namespace": "auth",
                                  "port": 80}],
                 "pathOverride": path, "headersToBackend": ["Set-Cookie"]},
        "headersToExtAuth": ["cookie"], "failOpen": False, "statusOnError": 503}}


@pytest.mark.parametrize(("part", "rule"), [
    ("open", {"targetRefs": TARGET, "authorization": {"defaultAction": "Allow"}}),
    ("closed", {"targetRefs": TARGET, "authorization": {"defaultAction": "Deny"}}),
    ("signed-in", check("/")),
    ("group", check("/?allowed_groups=team-a")),
])
def test_a_part_gives_the_route_its_rule(tmp_path, part, rule):
    docs = objects(sample(tmp_path, part, "public", notes={GROUP: "team-a"}))
    policy = docs["SecurityPolicy"]
    assert (policy["metadata"]["name"], policy["spec"]) == ("sample", rule)
    session = part in ("signed-in", "group")
    assert set(docs) == {"HTTPRoute", "SecurityPolicy"} | ({"EnvoyExtensionPolicy"} if session else set())
    if session:
        script = docs["EnvoyExtensionPolicy"]
        assert (script["metadata"]["name"], script["spec"]["targetRefs"]) == ("sample", TARGET)
        assert [s["type"] for s in script["spec"]["lua"]] == ["Inline"]
    kinds = [f["type"] for f in docs["HTTPRoute"]["spec"]["rules"][0]["filters"]]
    assert kinds == ["ResponseHeaderModifier"] * session + ["RequestHeaderModifier"]
    assert all(d["metadata"]["labels"] == {LABEL: "public"} for d in docs.values())


def test_the_script_is_the_one_of_the_edge_lab():
    spec = importlib.util.spec_from_file_location("edge_lab_objects", LAB)
    lab = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    tested = lab.LUA.lstrip("\n").replace('"lab.signin"', '"edge.signin"')
    tested = tested.replace(lab.SIGNIN, "https://oauth2.${SECRET_DOMAIN}/oauth2/start")
    policy = yaml.safe_load((PARTS / "signed-in/sign-in.yaml").read_text(encoding="utf-8"))
    assert [s["inline"] for s in policy["spec"]["lua"]] == [tested]


def test_the_script_is_the_one_that_the_admission_policy_permits():
    (policy,) = [d for d in yaml.safe_load_all(ADMISSION.read_text(encoding="utf-8"))
                 if d and d["kind"] == "ValidatingAdmissionPolicy" and d["metadata"]["name"] == "edge-extension-policies"]
    variables = {v["name"]: v["expression"] for v in policy["spec"]["variables"]}
    script = re.fullmatch(r"r'''(.*)'''\s*", variables["script"], re.DOTALL)[1]
    address = "https://oauth2.${SECRET_DOMAIN}/oauth2/start"
    assert f"'{address}'" in variables["scripts"] and "@SIGNIN@" in script
    sign_in = yaml.safe_load((PARTS / "signed-in/sign-in.yaml").read_text(encoding="utf-8"))
    assert [s["inline"].encode() for s in sign_in["spec"]["lua"]] == [script.replace("@SIGNIN@", address).encode()]


def test_a_group_route_with_no_group_does_not_build(tmp_path):
    assert build(sample(tmp_path, "group", "public")).returncode != 0


def test_a_route_with_no_list_of_filters_does_not_build(tmp_path):
    assert build(sample(tmp_path, "open", "public", filters=False)).returncode != 0


def test_there_are_routes():
    assert FOLDERS


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_a_route_folder_of_git(folder):
    doc = yaml.safe_load((folder / "kustomization.yaml").read_text(encoding="utf-8"))
    parts = [(folder / c).resolve() for c in doc["components"]]
    assert [p.parent for p in parts] == [PARTS, PARTS]
    assert parts[0].name in RULES and parts[1].name == "public"
    docs = objects(folder)
    route = docs["HTTPRoute"]
    assert {d["metadata"]["name"] for d in docs.values()} == {folder.name}
    assert all(d["metadata"]["labels"][LABEL] == "public" for d in docs.values())
    for rule in route["spec"]["rules"]:
        set_by = [f["requestHeaderModifier"] for f in rule["filters"] if f["type"] == "RequestHeaderModifier"]
        assert set_by == [{"set": [{"name": k, "value": v} for k, v in HEADERS.items()]}]
        for backend in rule.get("backendRefs", []):
            assert set(backend) == {"name", "port"}, "a Service of the namespace of the route, by its port"
