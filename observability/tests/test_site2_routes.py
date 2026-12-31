"""The public routes that site 2 leaves out.

Site 2 runs the internal ingress controller only. The patches of
kubernetes/clusters/wsl-02/apps/kustomization.yaml remove each Ingress of the
class nginx from the apps that both sites run, and keep the internal ones
under their names.
"""

import copy
import sys
from functools import cache
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist

walk = cache(classlist.walk)

# The Ingress keys of the values of each HelmRelease (or the names of its
# manifests): the public ones, then the internal ones.
APPS = {
    "home-assistant": ({"app", "mcp-refused"}, {"internal", "mcp-refused-internal"}),
    "jellyfin": ({"app"}, {"internal"}),
    "mealie": ({"app"}, {"mealie-embed", "mealie-embed-kiosk-login", "mealie-embed-refused"}),
    "ombi": ({"main", "redirect"}, set()),
    "ombi-f": ({"main"}, set()),
    "plausible": ({"plausible", "plausible-tracking"}, set()),
    "wizarr": ({"app"}, set()),
}


def patches(site, child):
    """The patches of a Kustomization as Flux gets it. The parent of the apps
    (kubernetes/clusters/<site>/apps.yaml) replaces the whole list, so a patch
    of the overlay counts only when accounts.py has copied it there."""
    found = child.doc["spec"].get("patches") or []
    text = (ROOT / f"kubernetes/clusters/{site}/apps.yaml").read_text(encoding="utf-8")
    (parent,) = [d for d in yaml.safe_load_all(text) if d["kind"] == "Kustomization"]
    for patch in parent["spec"]["patches"]:
        body = yaml.safe_load(patch["patch"])
        if patch.get("target", {}).get("name") == child.doc["metadata"]["name"] and isinstance(body, dict):
            found = body["spec"].get("patches", found)
    return found


def objects(site, app, patched=True):
    """The objects of the Kustomization of an app, with its patches of the
    site: the JSON patches of a HelmRelease, and the deletes."""
    child = walk(site)[f"flux-system/{app}"]
    docs = copy.deepcopy(child.build.docs)
    for patch in patches(site, child) if patched else []:
        body = yaml.safe_load(patch["patch"])
        if isinstance(body, list):
            for doc in docs:
                if classlist.matches(app, patch["target"], doc):
                    classlist.json_ops(app, doc, body)
        elif body.get("$patch") == "delete":
            gone = (body["kind"], body["metadata"]["name"])
            assert gone in [(d["kind"], d["metadata"]["name"]) for d in docs], gone
            docs = [d for d in docs if (d["kind"], d["metadata"]["name"]) != gone]
    return docs


def routes(docs):
    """The class of each Ingress that is on."""
    out = {}
    for doc in docs:
        if doc["kind"] == "Ingress":
            out[doc["metadata"]["name"]] = doc["spec"]["ingressClassName"]
        if doc["kind"] == "HelmRelease":
            for key, item in (doc["spec"]["values"].get("ingress") or {}).items():
                if item.get("enabled", True):
                    out[key] = item.get("className") or item.get("ingressClassName")
    return out


@pytest.mark.parametrize("app", APPS)
def test_site_2_has_the_internal_routes_only(app):
    public, internal = APPS[app]
    assert routes(objects("wsl-02", app)) == dict.fromkeys(internal, "nginx-internal")
    # Without the patches they are there, so this test sees them.
    both = dict.fromkeys(public, "nginx") | dict.fromkeys(internal, "nginx-internal")
    assert routes(objects("wsl-02", app, patched=False)) == both


@pytest.mark.parametrize("app", APPS)
def test_site_1_keeps_each_route(app):
    public, internal = APPS[app]
    both = dict.fromkeys(public, "nginx") | dict.fromkeys(internal, "nginx-internal")
    assert routes(objects("wsl", app)) == both


def test_the_internal_route_of_jellyfin_keeps_its_name():
    """The chart puts the key in the name only when more than one Ingress is
    on: with one left, the name comes from nameOverride."""
    (release,) = [d for d in objects("wsl-02", "jellyfin") if d["kind"] == "HelmRelease"]
    assert release["spec"]["values"]["ingress"]["internal"]["nameOverride"] == "internal"
