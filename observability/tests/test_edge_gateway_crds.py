"""The CRDs of the Gateway API and of Envoy Gateway
(kubernetes/apps/networking/envoy-gateway/crds).

The first tests read git only: the pins, the entry of each site, and that no
setting can delete a CRD. The tests of the chart fetch the pinned commit, drop
what the source ignores, render both releases, and compare the CRDs with
CRDS. Each check has faults that it must find.

An upgrade changes TAG, COMMIT and, where the release changes them, CRDS.
"""

import base64
import copy
import gzip
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist

CRD_DIR = ROOT / "kubernetes/apps/networking/envoy-gateway/crds"
URL = "https://github.com/envoyproxy/gateway"
TAG = "v1.10.1"
COMMIT = "e2c83b25ec870dfaec99f116ef971ddc08c8b075"
KEEP = "helm.sh/resource-policy"
CRD = "CustomResourceDefinition"
# Helm stores a release in one Secret, and a Secret holds 1 MiB. The rest is
# room for the next release of the chart.
SECRET_LIMIT = 1024 * 1024
ROOM = 0.9

GATEWAY_API = {
    "backendtlspolicies": {"v1", "v1alpha3"},
    "gatewayclasses": {"v1", "v1beta1"},
    "gateways": {"v1", "v1beta1"},
    "grpcroutes": {"v1"},
    "httproutes": {"v1", "v1beta1"},
    "listenersets": {"v1"},
    "referencegrants": {"v1", "v1beta1"},
    "tcproutes": {"v1", "v1alpha2"},
    "tlsroutes": {"v1", "v1alpha2", "v1alpha3"},
    "udproutes": {"v1", "v1alpha2"},
}
ENVOY_GATEWAY = (
    "backends", "backendtrafficpolicies", "clienttrafficpolicies", "envoyextensionpolicies",
    "envoypatchpolicies", "envoyproxies", "httproutefilters", "securitypolicies",
)
CRDS = {
    "gateway-api-crds": {f"{name}.gateway.networking.k8s.io": versions for name, versions in GATEWAY_API.items()},
    "envoy-gateway-crds": {f"{name}.gateway.envoyproxy.io": {"v1alpha1"} for name in ENVOY_GATEWAY},
}


def read_git() -> dict:
    docs = [d for p in sorted((CRD_DIR / "app").glob("*.yaml")) for d in yaml.safe_load_all(p.read_text())]
    return {
        "entry": yaml.safe_load((CRD_DIR / "ks.yaml").read_text()),
        "source_text": (CRD_DIR / "app/gitrepository.yaml").read_text(),
        **{(d["kind"], d["metadata"]["name"]): d for d in docs if "metadata" in d},
    }


def release(git: dict, name: str) -> dict:
    return git["HelmRelease", name]["spec"]


# ---------------------------------------------------------------- git only


def check_entry(git: dict) -> None:
    spec = git["entry"]["spec"]
    assert git["entry"]["metadata"]["name"] == "envoy-gateway-crds"
    assert spec["prune"] is False
    assert spec.get("deletionPolicy", "MirrorPrune") in ("MirrorPrune", "Orphan")
    assert spec["wait"] is True
    assert spec["path"] == "./" + str((CRD_DIR / "app").relative_to(ROOT))
    assert spec["sourceRef"] == {"kind": "GitRepository", "name": "flux-system"}


def check_objects(git: dict) -> None:
    assert {key for key in git if isinstance(key, tuple)} == {
        ("GitRepository", "envoy-gateway-crds"), *(("HelmRelease", name) for name in CRDS)}


def check_pins(git: dict) -> None:
    spec = git["GitRepository", "envoy-gateway-crds"]["spec"]
    assert spec["url"] == URL
    assert spec["ref"] == {"branch": f"release/{TAG.rpartition('.')[0]}", "commit": COMMIT}
    # The comment that Renovate reads, with the release of the commit.
    found = re.findall(r"datasource=(\S+) depName=(\S+)\n.*?([^\"'\s]+)\n", git["source_text"])
    assert found == [("github-releases", "envoyproxy/gateway", TAG)]
    for name in CRDS:
        chart = release(git, name)["chart"]["spec"]
        assert chart["sourceRef"] == {"kind": "GitRepository", "name": "envoy-gateway-crds"}
        assert chart["reconcileStrategy"] == "Revision"


def check_no_delete(git: dict) -> None:
    for name in CRDS:
        spec = release(git, name)
        for action in ("install", "upgrade"):
            assert spec[action].get("strategy") == {"name": "RetryOnFailure"}, (name, action)
            assert not {"remediation", "cleanupOnFail", "force"} & set(spec[action]), (name, action)
        assert not {"rollback", "uninstall"} & set(spec), name
        # The release stays under its first name and place: a change of one
        # of these is an uninstall and a new install.
        assert not {"releaseName", "targetNamespace", "storageNamespace", "serviceAccountName"} & set(spec), name
    crds = release(git, "envoy-gateway-crds")
    assert (crds["install"]["crds"], crds["upgrade"]["crds"]) == ("CreateReplace", "CreateReplace")


GIT_CHECKS = (check_entry, check_objects, check_pins, check_no_delete)


@pytest.mark.parametrize("check", GIT_CHECKS, ids=lambda c: c.__name__)
def test_git(check):
    check(read_git())


def at(*path, value):
    """A fault: sets the value at a path of the documents of git."""
    def fault(git: dict) -> None:
        node = git
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return fault


API = ("HelmRelease", "gateway-api-crds")
ENVOY = ("HelmRelease", "envoy-gateway-crds")
SOURCE = ("GitRepository", "envoy-gateway-crds")


@pytest.mark.parametrize(("check", "fault"), [
    (check_entry, at("entry", "spec", "prune", value=True)),
    (check_entry, at("entry", "spec", "deletionPolicy", value="Delete")),
    (check_entry, at("entry", "spec", "wait", value=False)),
    (check_entry, at("entry", "spec", "path", value="./kubernetes/apps/networking")),
    (check_entry, at("entry", "spec", "sourceRef", "name", value="other")),
    (check_objects, at(("ConfigMap", "more"), value={})),
    (check_pins, at(SOURCE, "spec", "ref", "commit", value="0" * 40)),
    (check_pins, at(SOURCE, "spec", "ref", value={"tag": TAG})),
    (check_pins, at(SOURCE, "spec", "url", value="https://github.com/example/gateway")),
    (check_pins, at("source_text", value="")),
    (check_pins, at(API, "spec", "chart", "spec", "reconcileStrategy", value="ChartVersion")),
    (check_no_delete, at(API, "spec", "install", value={"remediation": {"retries": 3}})),
    (check_no_delete, at(API, "spec", "install", "remediation", value={"remediateLastFailure": True})),
    (check_no_delete, at(API, "spec", "upgrade", "strategy", "name", value="RemediateOnFailure")),
    (check_no_delete, at(API, "spec", "upgrade", "cleanupOnFail", value=True)),
    (check_no_delete, at(API, "spec", "rollback", value={"cleanupOnFail": True})),
    (check_no_delete, at(API, "spec", "releaseName", value="other")),
    (check_no_delete, at(ENVOY, "spec", "upgrade", "crds", value="Skip")),
])
def test_git_finds_a_fault(check, fault):
    git = read_git()
    fault(git)
    with pytest.raises(AssertionError):
        check(git)


@pytest.mark.parametrize("site", classlist.SITES)
def test_each_site_has_the_entry(site):
    child = classlist.walk(site)["flux-system/envoy-gateway-crds"]
    check_entry({"entry": child.doc})
    assert not {"patches", "targetNamespace"} & set(child.doc["spec"])


# ---------------------------------------------------------------- the charts


@pytest.fixture(scope="module")
def upstream(tmp_path_factory) -> Path:
    """The files of the pinned commit."""
    path = tmp_path_factory.mktemp("upstream")
    for args in (["init", "-q"], ["fetch", "-q", "--depth", "1", URL + ".git", COMMIT],
                 ["checkout", "-q", "FETCH_HEAD"]):
        done = subprocess.run(["git", "-C", str(path), *args], check=False, capture_output=True,
                              text=True, timeout=300)
        if done.returncode and not os.environ.get("CI"):
            pytest.skip(f"no fetch of the commit: {done.stderr[-200:]}")
        assert done.returncode == 0, done.stderr
    return path


def artifact(git: dict, upstream: Path, tmp_path: Path) -> list[str]:
    """The files that the source leaves in the artifact."""
    rules = tmp_path / "ignore"
    rules.write_text(git["GitRepository", "envoy-gateway-crds"]["spec"]["ignore"])
    def files(*args):
        return set(subprocess.run(["git", "-C", str(upstream), "ls-files", "-c", *args],
                                  capture_output=True, text=True, check=True).stdout.split("\n")) - {""}
    return sorted(files() - files("-i", "-X", str(rules)))


def post_render(spec: dict, docs: list[dict]) -> list[dict]:
    for renderer in spec.get("postRenderers", []):
        for patch in renderer["kustomize"]["patches"]:
            body = yaml.safe_load(patch["patch"])
            hit = [d for d in docs if classlist.matches("post renderer", patch["target"], d)]
            assert hit, f"a patch with no object: {patch['target']}"
            if body.get("$patch") == "delete":
                docs = [d for d in docs if d not in hit]
                continue
            meta = {k: v for k, v in body["metadata"].items() if k != "name"}
            docs = [classlist.merge("post renderer", d, {"metadata": meta}) if d in hit else d for d in docs]
    return docs


def render(git: dict, upstream: Path, files: list[str], name: str) -> dict:
    """What Helm makes of one release: the objects of its crds/ folder, the
    objects of its templates, and the size of its record."""
    spec = release(git, name)
    root = spec["chart"]["spec"]["chart"].removeprefix("./") + "/"
    chart = {f.removeprefix(root): (upstream / f).read_text() for f in files if f.startswith(root)}
    assert "Chart.yaml" in chart, name
    values = yaml.safe_load(chart["values.yaml"])
    crds, objects = [], []
    for path, text in chart.items():
        if path.startswith("crds/"):
            crds += [d for d in yaml.load_all(text, Loader=yaml.CSafeLoader) if d]
        elif path.startswith("templates/"):
            # The one form of a template that this test reads: a file of plain
            # objects in one condition on the values of the channel.
            lines = text.strip().split("\n")
            condition = ('{{- if and .Values.crds.gatewayAPI.enabled '
                         '(eq .Values.crds.gatewayAPI.channel "standard") }}')
            assert [line for line in lines if "{{" in line] == [condition, "{{- end }}"], path
            chosen = classlist.merge("values", values, spec.get("values", {}))["crds"]["gatewayAPI"]
            if chosen["enabled"] is True and chosen["channel"] == "standard":
                body = "\n".join(line for line in lines if "{{" not in line)
                objects += [d for d in yaml.load_all(body, Loader=yaml.CSafeLoader) if d]
    objects = post_render(spec, objects)
    manifest = "---\n".join(yaml.dump(d, Dumper=yaml.CSafeDumper) for d in objects)
    return {"crds": crds, "objects": objects, "size": record_size(chart, values, spec, manifest)}


def record_size(chart: dict, values: dict, spec: dict, manifest: str) -> int:
    """The size of the release in its Secret: the JSON of the release, with
    each file of the chart in base64, then gzip, then base64 (encodeRelease in
    the release storage of Helm)."""
    def entry(path):
        return {"name": path, "data": base64.b64encode(chart[path].encode()).decode(),
                "modtime": "2026-12-31T00:00:00.000000000Z"}
    templates = [entry(p) for p in chart if p.startswith("templates/")]
    files = [entry(p) for p in chart if not p.startswith("templates/") and p not in ("Chart.yaml", "values.yaml")]
    record = {"chart": {"metadata": yaml.safe_load(chart["Chart.yaml"]), "templates": templates,
                        "values": values, "files": files},
              "config": spec.get("values", {}), "manifest": manifest, "version": 1, "namespace": "networking"}
    return len(base64.b64encode(gzip.compress(json.dumps(record).encode(), 9)))


def check_charts(git: dict, upstream: Path, tmp_path: Path) -> dict[str, int]:
    files = artifact(git, upstream, tmp_path)
    sizes = {}
    for name, want in CRDS.items():
        made = render(git, upstream, files, name)
        for doc in made["crds"] + made["objects"]:
            assert doc["kind"] == CRD, f"{name}: {doc['kind']} {doc['metadata']['name']}"
        got = {d["metadata"]["name"]: {v["name"] for v in d["spec"]["versions"]}
               for d in made["crds"] + made["objects"]}
        assert got == want, name
        for doc in made["objects"]:
            assert doc["metadata"]["annotations"].get(KEEP) == "keep", doc["metadata"]["name"]
        sizes[name] = made["size"]
        assert made["size"] < ROOM * SECRET_LIMIT, (name, made["size"])
    assert not render(git, upstream, files, "envoy-gateway-crds")["objects"]
    return sizes


def test_the_charts_hold_the_crds_and_nothing_else(upstream, tmp_path):
    print(check_charts(read_git(), upstream, tmp_path))


def ignore_less(line: str):
    """A fault: the source ignores one path less."""
    def fault(git: dict) -> None:
        spec = git["GitRepository", "envoy-gateway-crds"]["spec"]
        assert line + "\n" in spec["ignore"]
        spec["ignore"] = spec["ignore"].replace(line + "\n", "", 1)
    return fault


def patch_less(index: int):
    """A fault: the post renderer has one patch less."""
    def fault(git: dict) -> None:
        del release(git, "gateway-api-crds")["postRenderers"][0]["kustomize"]["patches"][index]
    return fault


@pytest.mark.parametrize("fault", [
    patch_less(0), patch_less(1), patch_less(2),
    ignore_less("/charts/gateway-crds-helm/templates/*"),
    ignore_less("/charts/gateway-helm/charts/crds/templates"),
    ignore_less("/charts/gateway-helm/charts/crds/crds/*"),
    ignore_less("!/charts/gateway-helm/charts/crds/crds/generated"),
    at(API, "spec", "values", "crds", "gatewayAPI", "channel", value="experimental"),
    at(API, "spec", "values", "crds", "gatewayAPI", "enabled", value=False),
], ids=["no keep", "with the policy", "with its binding", "each channel", "the template of the subchart",
        "the other CRD file", "no CRD of Envoy Gateway", "another channel", "off"])
def test_the_charts_find_a_fault(fault, upstream, tmp_path):
    git = copy.deepcopy(read_git())
    fault(git)
    with pytest.raises(AssertionError):
        check_charts(git, upstream, tmp_path)


def test_a_release_over_the_limit_is_found(upstream, tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "ROOM", 0.5)
    with pytest.raises(AssertionError):
        check_charts(read_git(), upstream, tmp_path)
