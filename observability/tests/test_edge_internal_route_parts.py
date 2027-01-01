"""The parts of a route of the internal Gateway (kubernetes/components/edge-route).

Each part is built with kustomize on a made-up route, and compared with what
it must give. Then each route folder of git that lists the part `internal` is
checked: its parts, their order, and the label on each object. The same check
must refuse each made-up folder with a fault. No message names a host.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PARTS = ROOT / "kubernetes/components/edge-route"
SESSION = {"signed-in", "group"}
RULES = {"open", "closed"} | SESSION
# Each part with the rules that it goes with. The first two stand before
# `internal`, the other two after it.
BEFORE = {"https-backend": RULES, "authorization-from-check": SESSION}
AFTER = {"drop-authorization": {"open"}, "plain-http": {"open", "closed"}}
KINDS = {"HTTPRoute", "SecurityPolicy", "EnvoyExtensionPolicy", "BackendTrafficPolicy", "BackendTLSPolicy",
         "HTTPRouteFilter"}
LABEL = "edge.home.arpa/gateway"
NOTES = {"edge.home.arpa/group": "team-a", "edge.home.arpa/backend-ca": "app-ca",
         "edge.home.arpa/backend-host": "app.sample.svc"}
PARENT = {"group": "gateway.networking.k8s.io", "kind": "Gateway", "name": "internal", "namespace": "networking"}
PUBLIC_SIGN_IN = "https://oauth2.${SECRET_DOMAIN}/oauth2/start"
ADDRESS = "%DOWNSTREAM_REMOTE_ADDRESS_WITHOUT_PORT%"
HEADERS = [{"name": "X-Real-IP", "value": ADDRESS}, {"name": "X-Forwarded-For", "value": ADDRESS},
           {"name": "X-Forwarded-Host", "value": "%REQ(:authority)%"}]
SIGN_IN = "https://oauth2.${INTERNAL_DOMAIN}/oauth2/start"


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
    return {d["kind"]: d for d in yaml.safe_load_all(out.stdout) if d}


def sample(tmp_path, *parts, notes=None, second=None):
    here = tmp_path.resolve() / "sample"
    here.mkdir()
    route = {"apiVersion": "gateway.networking.k8s.io/v1", "kind": "HTTPRoute",
             "metadata": {"name": "sample", "annotations": NOTES if notes is None else notes},
             "spec": {"rules": [{"filters": [], "backendRefs": [{"name": "app", "port": 443}]}]}}
    if second is not None:
        route["spec"]["rules"].append({"filters": second, "backendRefs": [{"name": "app", "port": 443}]})
    (here / "route.yaml").write_text(yaml.safe_dump(route), encoding="utf-8")
    (here / "kustomization.yaml").write_text(yaml.safe_dump({
        "resources": ["route.yaml"], "components": [os.path.relpath(PARTS / p, here) for p in parts]}), encoding="utf-8")
    return here


def parts_of(folder):
    doc = yaml.safe_load((folder / "kustomization.yaml").read_text(encoding="utf-8"))
    return [p.name for p in ((folder / c).resolve() for c in doc.get("components", [])) if p.parent == PARTS]


def modifiers(rule):
    return [f["requestHeaderModifier"] for f in rule.get("filters", []) if f["type"] == "RequestHeaderModifier"]


def faults(folder):
    names = parts_of(folder)
    if "internal" not in names:
        return ["no part internal"]
    at = names.index("internal")
    rule, before, after = names[0], names[1:at], names[at + 1:]
    found = [] if rule in RULES else ["the first part is no rule"]
    found += [f"{p} before internal" for p in before if p not in BEFORE]
    found += [f"{p} after internal" for p in after if p not in AFTER]
    found += [f"{p} with {rule}" for p in before + after if rule not in {**BEFORE, **AFTER}.get(p, RULES)]
    docs = objects(folder)
    found += [f"kind {k}" for k in sorted(set(docs) - KINDS)]
    found += [f"name of {k}" for k, d in docs.items() if d["metadata"]["name"] != folder.name]
    found += [f"label of {k}" for k, d in docs.items() if d["metadata"].get("labels", {}).get(LABEL) != "internal"]
    # The parts reach the first rule. A route writes the headers of another one.
    want = {"set": HEADERS} | ({"remove": ["Authorization"]} if "drop-authorization" in after else {})
    rules = docs["HTTPRoute"]["spec"]["rules"] if "HTTPRoute" in docs else []
    found += [f"headers of rule {n}" for n, one in enumerate(rules, 1) if modifiers(one) != [want]]
    return found


FOLDERS = sorted(p.parent for p in (ROOT / "kubernetes/apps").rglob("routes/*/kustomization.yaml")
                 if "internal" in parts_of(p.parent))


def headers(route):
    return modifiers(route["spec"]["rules"][0])


@pytest.mark.parametrize("rule", sorted(RULES))
def test_the_internal_part(tmp_path, rule):
    folder = sample(tmp_path, rule, "internal")
    assert faults(folder) == []
    docs = objects(folder)
    assert docs["HTTPRoute"]["spec"]["parentRefs"] == [{**PARENT, "sectionName": "https"}]
    assert ("EnvoyExtensionPolicy" in docs) == (rule in SESSION)


def test_both_gateways_give_an_app_the_same_headers(tmp_path):
    (tmp_path / "a").mkdir()
    internal = headers(objects(sample(tmp_path, "open", "internal"))["HTTPRoute"])
    public = headers(objects(sample(tmp_path / "a", "open", "public"))["HTTPRoute"])
    assert internal == public
    assert internal == [{"set": HEADERS}]


@pytest.mark.parametrize("rule", sorted(SESSION))
def test_only_the_address_of_the_sign_in_changes(tmp_path, rule):
    policy = yaml.safe_load((PARTS / "signed-in/sign-in.yaml").read_text(encoding="utf-8"))
    script = policy["spec"]["lua"][0]["inline"]
    assert script.count(PUBLIC_SIGN_IN) == 1
    docs = objects(sample(tmp_path, rule, "internal"))
    assert [s["inline"] for s in docs["EnvoyExtensionPolicy"]["spec"]["lua"]] == [script.replace(PUBLIC_SIGN_IN, SIGN_IN)]


def test_an_https_app_is_checked_against_its_ca(tmp_path):
    folder = sample(tmp_path, "open", "https-backend", "internal")
    assert faults(folder) == []
    assert objects(folder)["BackendTLSPolicy"]["spec"] == {
        "targetRefs": [{"group": "", "kind": "Service", "name": "app"}],
        "validation": {"caCertificateRefs": [{"group": "", "kind": "Secret", "name": "app-ca"}],
                       "hostname": "app.sample.svc"}}


@pytest.mark.parametrize("missing", ["edge.home.arpa/backend-ca", "edge.home.arpa/backend-host"])
def test_an_https_app_with_no_ca_or_no_name_does_not_build(tmp_path, missing):
    notes = {k: v for k, v in NOTES.items() if k != missing}
    assert build(sample(tmp_path, "open", "https-backend", "internal", notes=notes)).returncode != 0


def test_authorization_is_removed(tmp_path):
    folder = sample(tmp_path, "open", "internal", "drop-authorization")
    assert faults(folder) == []
    (both,) = headers(objects(folder)["HTTPRoute"])
    assert both == {"set": HEADERS, "remove": ["Authorization"]}


@pytest.mark.parametrize("rule", sorted(SESSION))
def test_authorization_comes_from_the_check(tmp_path, rule):
    folder = sample(tmp_path, rule, "authorization-from-check", "internal")
    assert faults(folder) == []
    check = objects(folder)["SecurityPolicy"]["spec"]["extAuth"]
    assert check["http"]["headersToBackend"] == ["Set-Cookie", "Authorization"]
    assert (check["failOpen"], check["headersToExtAuth"]) == (False, ["cookie"])


def test_a_route_on_http_too(tmp_path):
    folder = sample(tmp_path, "open", "internal", "plain-http")
    assert faults(folder) == []
    assert objects(folder)["HTTPRoute"]["spec"]["parentRefs"] == [PARENT]


@pytest.mark.parametrize("parts", [
    ("open", "authorization-from-check", "internal"),  # no check to take it from
    ("signed-in", "internal", "drop-authorization"),  # the first filter is another one
    ("open", "drop-authorization", "internal"),
    ("open", "plain-http", "internal"),
    ("open", "public", "plain-http"),
])
def test_parts_that_do_not_fit_do_not_build(tmp_path, parts):
    assert build(sample(tmp_path, *parts)).returncode != 0


@pytest.mark.parametrize(("parts", "fault"), [
    (("internal",), "the first part is no rule"),
    (("open", "public"), "no part internal"),
    (("open", "public", "internal"), "public before internal"),
    (("open", "closed", "internal"), "closed before internal"),
    (("open", "internal", "https-backend"), "label of BackendTLSPolicy"),
    (("signed-in", "internal", "plain-http"), "plain-http with signed-in"),
])
def test_a_folder_with_a_fault_is_refused(tmp_path, monkeypatch, parts, fault):
    # Two rules give one kind twice, and kustomize refuses that build itself.
    if parts[1:2] == ("closed",) or parts == ("internal",):
        monkeypatch.setitem(globals(), "objects", lambda _: {})
    assert fault in faults(sample(tmp_path, *parts))


@pytest.mark.parametrize(("parts", "second", "good"), [
    ((), {"set": HEADERS}, True),
    ((), {"set": HEADERS[:2]}, False),
    ((), None, False),
    (("drop-authorization",), {"set": HEADERS, "remove": ["Authorization"]}, True),
    (("drop-authorization",), {"set": HEADERS}, False),
])
def test_the_second_rule_of_a_route(tmp_path, parts, second, good):
    filters = [] if second is None else [{"type": "RequestHeaderModifier", "requestHeaderModifier": second}]
    folder = sample(tmp_path, "open", "internal", *parts, second=filters)
    assert faults(folder) == ([] if good else ["headers of rule 2"])


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_a_route_folder_of_git(folder):
    assert faults(folder) == []
