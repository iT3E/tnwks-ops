"""The public routes of the Gateway API are on site 1 only.

Both sites apply some apps from one folder. Each Flux Kustomization with a
route folder is built the way Flux does, with the patches and the components
that its site gives it.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist

PUBLIC = "edge.home.arpa/gateway"
GRANT = ROOT / "kubernetes/apps/auth/oauth2-proxy/app/referencegrant.yaml"


def flux_build(child, tmp_path):
    tool = next((t for t in (["kustomize", "build"], ["kubectl", "kustomize"]) if shutil.which(t[0])), None)
    if tool is None:
        if os.environ.get("CI"):
            pytest.fail("kustomize or kubectl is needed to build the apps")
        pytest.skip("kustomize not installed")
    spec, folder, here = child.doc["spec"], ROOT / child.path, tmp_path.resolve() / child.doc["metadata"]["name"]
    here.mkdir()
    top = {"resources": [os.path.relpath(folder, here)], "patches": spec.get("patches") or [],
           "components": [os.path.relpath((folder / c).resolve(), here) for c in spec.get("components") or []]}
    if spec.get("targetNamespace"):
        top["namespace"] = spec["targetNamespace"]
    (here / "kustomization.yaml").write_text(yaml.safe_dump(top), encoding="utf-8")
    out = subprocess.run([*tool, "--load-restrictor=LoadRestrictionsNone", str(here)],
                         capture_output=True, text=True, timeout=120, check=False)
    assert out.returncode == 0, (child.key, out.stderr.strip().splitlines()[-1:])
    return [d for d in yaml.safe_load_all(out.stdout) if d]


def public_objects(site, tmp_path):
    children = [c for c in classlist.walk(site).values() if any((ROOT / c.path).rglob("routes/*/kustomization.yaml"))]
    assert children
    return [d for c in children for d in flux_build(c, tmp_path)
            if (d["metadata"].get("labels") or {}).get(PUBLIC) == "public"]


def test_site_1_has_each_public_route(tmp_path):
    folders = [p.parent.name for p in (ROOT / "kubernetes/apps").rglob("routes/*/kustomization.yaml")]
    docs = public_objects("wsl", tmp_path)
    # Flux gives an object no namespace of its own.
    assert all(d["metadata"].get("namespace") for d in docs)
    assert sorted(d["metadata"]["name"] for d in docs if d["kind"] == "HTTPRoute") == sorted(folders)
    # The sign-in server lets exactly the namespaces ask that have a check.
    asking = {d["metadata"]["namespace"] for d in docs if d["kind"] == "SecurityPolicy" and "extAuth" in d["spec"]}
    grant = yaml.safe_load(GRANT.read_text(encoding="utf-8"))
    assert {f["namespace"] for f in grant["spec"]["from"]} == asking


def test_site_2_has_no_public_route(tmp_path):
    assert public_objects("wsl-02", tmp_path) == []


def test_the_parent_of_the_apps_of_site_2_changes_no_components(tmp_path):
    # The part no-public comes by spec.components, which a patch of the
    # parent (clusters/wsl-02/apps.yaml) can replace or empty.
    children = classlist.walk("wsl-02")
    parent = classlist.APPS_PARENT["wsl-02"]
    own = {c.doc["metadata"]["name"]: c.doc["spec"].get("components") for c in children.values() if c.parent == parent}
    applied = {d["metadata"]["name"]: d["spec"].get("components") for d in flux_build(children[parent], tmp_path)
               if classlist.is_kind(d, "kustomize.toolkit.fluxcd.io", "Kustomization")}
    assert any(own.values())
    assert applied == own
