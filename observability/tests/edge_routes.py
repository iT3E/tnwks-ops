"""The route objects of both sites and the access rule of each one, from git.

A helper of test_edge_routes.py. It builds each Flux Kustomization of a site
the way Flux does (the walk of
kubernetes/apps/flux-system/admission/classlist.py, then a kustomize build
with the patches, the components and the namespace of the Kustomization, the
patches as its parent gives them), and reads the route objects of the result:

- each Ingress and each HTTPRoute that is a manifest;
- each Ingress and each HTTPRoute that the values of a HelmRelease turn on,
  with the name that the chart gives it (CHARTS). No chart is rendered.

A form that this module does not read stops it (Unread): a route that it
skipped would pass with no rule. Its messages name objects and settings,
never a host or a value.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist

RULES = ROOT / "kubernetes/apps/networking/envoy-gateway/rules.yaml"
SITES = classlist.SITES

INGRESS, ROUTE = "Ingress", "HTTPRoute"
POLICY, GATEWAY, RELEASE = "SecurityPolicy", "Gateway", "HelmRelease"
READ = (INGRESS, ROUTE, POLICY, GATEWAY, RELEASE)
# The other routes of the Gateway API: nothing here reads their rule.
OTHER_ROUTES = ("GRPCRoute", "TCPRoute", "TLSRoute", "UDPRoute")
KIND = re.compile(r"^kind: (\w+)$", re.MULTILINE)
VARIABLE = re.compile(r"\$\{(\w+)(?::[=-]([^}]*))?\}")

OPEN, CLOSED, SIGNED_IN, GROUP = "open", "closed", "signed-in", "group"
# A route of the Gateway API with no policy of its own: the policy of its
# Gateway refuses each request. One for each Gateway, to test that refusal.
REFUSED = "refused"
A_RULE = re.compile(r"open|closed|signed-in|refused|group [a-z0-9]+(-[a-z0-9]+)*")

NGINX = "nginx.ingress.kubernetes.io/"
# The annotations that decide who gets in. Another one of these forms stops
# the reader.
WHO = re.compile(r"auth-|.*snippet|.*source-range|satisfy|.*global-auth|limit-(allow|white)list|.*modsecurity")
WHO_READ = {"auth-url", "auth-signin", "auth-response-headers", "denylist-source-range"}
EVERYONE = "0.0.0.0/0,::/0"
# The sign-in server, and its check of a session.
SIGN_IN = ("http", "oauth2-proxy.auth.svc.cluster.local", 80)
CHECK = "/oauth2/auth"
# The same check for a route of the Gateway API, which needs the answer 200:
# CHECK answers 202.
CHECK_200 = "/"
# The controller itself: it says yes to each request, so this is no sign-in.
ALWAYS_YES = "http://127.0.0.1:10246/healthz"


class Unread(Exception):
    """A form of a route or of a rule that this module does not read."""


@dataclass
class Site:
    """The routes of a site, as namespace/name with each rule that an object
    of that name has. unserved: the Ingress objects of a class that no
    controller of the site serves. faults: what breaks a rule by itself."""

    routes: dict[str, set[str]] = field(default_factory=dict)
    unserved: dict[str, str] = field(default_factory=dict)
    faults: list[str] = field(default_factory=list)


def tool() -> list[str]:
    if shutil.which("kustomize"):
        return ["kustomize", "build"]
    if shutil.which("kubectl"):
        return ["kubectl", "kustomize"]
    if os.environ.get("CI"):
        pytest.fail("kustomize or kubectl is needed to build the sites")
    pytest.skip("kustomize not installed")


def settings(site: str) -> dict[str, str]:
    path = ROOT / f"kubernetes/clusters/{site}/cluster-settings.yaml"
    return {k: str(v) for k, v in yaml.safe_load(path.read_text(encoding="utf-8"))["data"].items()}


def substitute(text: str, values: dict[str, str]) -> str:
    """The variables of Flux. One with no value in git and no default stays."""
    return VARIABLE.sub(lambda m: values.get(m[1], m[2] if m[2] is not None else m[0]), text)


def flux_build(child: classlist.Child, values: dict[str, str], wanted=(*READ, *OTHER_ROUTES)) -> list[dict]:
    """The objects that Flux applies for a Kustomization, of these kinds."""
    spec = child.doc["spec"]
    folder = ROOT / child.path
    with tempfile.TemporaryDirectory() as tmp:
        here = Path(tmp).resolve()

        def near(path: Path) -> str:
            return os.path.relpath(path.resolve(), here)

        own = any((folder / n).exists() for n in classlist.KUSTOMIZE_FILES)
        files = [folder] if own else [f for f in sorted(folder.rglob("*")) if f.suffix in (".yaml", ".yml")]
        top = {"resources": [near(f) for f in files], "patches": spec.get("patches") or [],
               "components": [near(folder / c) for c in spec.get("components") or []]}
        if spec.get("targetNamespace"):
            top["namespace"] = spec["targetNamespace"]
        (here / "kustomization.yaml").write_text(yaml.safe_dump(top), encoding="utf-8")
        out = subprocess.run([*tool(), "--load-restrictor=LoadRestrictionsNone", str(here)],
                             capture_output=True, text=True, timeout=120, check=False)
    if out.returncode:
        raise Unread(f"{child.key}: kustomize: {out.stderr.strip().splitlines()[-1:]}")
    values = values | {k: str(v) for k, v in ((spec.get("postBuild") or {}).get("substitute") or {}).items()}
    docs = []
    for text in re.split(r"^---$", out.stdout, flags=re.MULTILINE):
        kinds = KIND.findall(text)
        if set(kinds) & set(wanted):
            docs.append(yaml.safe_load(substitute(text, values)))
    return docs


def parent_patches(site: str) -> dict[str, list]:
    """The patches that the parent of the apps (apps.yaml of the site) gives a
    child, by its name. Its list replaces the one of the child, which the walk
    of classlist.py does not read."""
    path = ROOT / f"kubernetes/clusters/{site}/apps.yaml"
    (parent,) = [d for d in classlist.load(path) if d["kind"] == "Kustomization"]
    out = {}
    for patch in parent["spec"].get("patches") or []:
        body, target = yaml.safe_load(patch["patch"]), patch.get("target") or {}
        if isinstance(body, dict) and "patches" in (body.get("spec") or {}):
            if not re.fullmatch(r"[a-z0-9-]+", target.get("name", "")):
                raise Unread(f"{site}: patches of the parent for more than one child")
            out[target["name"]] = body["spec"]["patches"]
    return out


@cache
def objects(site: str) -> tuple[dict, ...]:
    values = settings(site)
    children, given = list(classlist.walk(site).values()), parent_patches(site)
    for child in children:
        name = child.doc["metadata"]["name"]
        if name in given:
            child.doc["spec"]["patches"] = given[name]
    with ThreadPoolExecutor(4) as pool:
        return tuple(d for docs in pool.map(lambda c: flux_build(c, values), children) for d in docs)


# --- the routes of a HelmRelease


def fullname(release: str, chart: str, values: dict) -> str:
    """The usual name of a chart: the release, with the chart when the release
    does not hold it."""
    if values.get("fullnameOverride"):
        return values["fullnameOverride"]
    name = values.get("nameOverride") or chart
    return release if name in release else f"{release}-{name}"


def one(suffix: str = ""):
    """A chart with one object at this place, off by default."""
    def names(release, chart, values, part):
        return [(fullname(release, chart, values) + suffix, part)] if part.get("enabled") else []
    return names


def common(release, chart, values, part):
    """app-template: a map of objects, each on by default. The name has the
    key only when more than one is on."""
    if set(values.get("global") or {}) & {"nameOverride", "fullnameOverride", "annotations"}:
        raise Unread("a global name or annotation")
    on = {k: v for k, v in part.items() if v.get("enabled", True)}
    out = []
    for key, item in on.items():
        extra = item.get("nameOverride") or (key if len(on) > 1 else release)
        out.append((release if extra == release else f"{release}-{extra}", item))
    return out


def old_common(release, chart, values, part):
    """The charts on the older common library: main has the name of the
    release, and another key goes after it."""
    base = fullname(release, chart, values)
    return [(base if key == "main" else f"{base}-{item.get('nameOverride') or key}", item)
            for key, item in part.items() if item.get("enabled")]


# The charts whose routes this module names, by the place in the values.
CHARTS = {
    "app-template": {"ingress": common, "route": common},
    "alloy": {"ingress": one()},
    "grafana": {"ingress": one()},
    "hajimari": {"ingress": old_common},
    "kube-prometheus-stack": {"prometheus.ingress": one("-prometheus")},
    "oauth2-proxy": {"ingress": one()},
    "ombi": {"ingress": old_common},
    "prometheus-blackbox-exporter": {"ingress": one()},
    "weave-gitops": {"ingress": one()},
}
PLACES = {"ingress": INGRESS, "ingresses": INGRESS, "route": ROUTE, "routes": ROUTE,
          "httpRoute": ROUTE, "httproute": ROUTE}


def places(values, where=()):
    """Each part of the values that can turn a route on, and each object of a
    route kind in them."""
    if isinstance(values, list):
        for item in values:
            yield from places(item, where)
    if not isinstance(values, dict):
        return
    if values.get("kind") in (INGRESS, ROUTE, *OTHER_ROUTES) and "apiVersion" in values:
        yield ".".join(where), None
    for key, value in values.items():
        if any("networkpolic" in str(w).lower() for w in (*where, key)):
            continue
        if key in PLACES and isinstance(value, dict) and value:
            yield ".".join((*where, key)), value
        else:
            yield from places(value, (*where, str(key)))


def is_off(part: dict) -> bool:
    return part.get("enabled") is False


def helm_routes(doc: dict):
    """(kind, name, part of the values) of each route of a HelmRelease."""
    spec, name = doc["spec"], doc["metadata"]["name"]
    if any(kind in str(spec.get("postRenderers") or "") for kind in (INGRESS, ROUTE)):
        raise Unread(f"HelmRelease {name}: a post renderer of a route")
    chart = ((spec.get("chart") or {}).get("spec") or {}).get("chart") or (spec.get("chartRef") or {}).get("name")
    release = spec.get("releaseName") or name
    if spec.get("targetNamespace") and not spec.get("releaseName"):
        release = f"{spec['targetNamespace']}-{name}"
    values = spec.get("values") or {}
    for where, part in places(values):
        if part is not None and is_off(part):
            continue
        names = CHARTS.get(chart, {}).get(where)
        if part is None or names is None:
            raise Unread(f"HelmRelease {name}: chart {chart}, a route at {where or 'the top'}")
        for route, item in names(release, chart, values, part):
            yield PLACES[where.rpartition(".")[2]], route, item


# --- the rule of an Ingress


def session_rule(where: str, path: str, query: str, check: str) -> str:
    if path != check:
        raise Unread(f"{where}: the path of the check")
    if not query:
        return SIGNED_IN
    group = re.fullmatch(r"allowed_groups=([a-z0-9]+(?:-[a-z0-9]+)*)", query)
    if not group:
        raise Unread(f"{where}: the query of the check")
    return f"{GROUP} {group[1]}"


def server(url: str):
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or {"http": 80, "https": 443}.get(parts.scheme)


def ingress_rule(where: str, annotations: dict, sign_in: set) -> str:
    who = {k.removeprefix(NGINX): str(v) for k, v in annotations.items()
           if k.startswith(NGINX) and WHO.fullmatch(k.removeprefix(NGINX)) or
           k.startswith(NGINX + "auth-")}
    if set(who) - WHO_READ:
        raise Unread(f"{where}: {sorted(set(who) - WHO_READ)}")
    deny, url = who.get("denylist-source-range"), who.get("auth-url")
    if deny is not None:
        if deny.replace(" ", "") != EVERYONE or url:
            raise Unread(f"{where}: denylist-source-range that does not refuse everyone, or with a check")
        return CLOSED
    if url is None or url == ALWAYS_YES:
        if "auth-signin" in who:
            raise Unread(f"{where}: auth-signin with no check")
        return OPEN
    if server(url) not in sign_in:
        raise Unread(f"{where}: auth-url of another server")
    return session_rule(where, urlsplit(url).path, urlsplit(url).query, CHECK)


# --- the rule of a route of the Gateway API


def policy_rule(where: str, spec: dict) -> str:
    """The rule of a SecurityPolicy: one of the four forms, and nothing else."""
    spec = {k: v for k, v in spec.items() if k not in ("targetRef", "targetRefs")}
    if set(spec) == {"authorization"} and set(spec["authorization"]) == {"defaultAction"}:
        found = {"Allow": OPEN, "Deny": CLOSED}.get(spec["authorization"]["defaultAction"])
        if found:
            return found
    if set(spec) == {"extAuth"} and "http" in spec["extAuth"] and "grpc" not in spec["extAuth"]:
        check = spec["extAuth"]
        if check.get("failOpen"):
            raise Unread(f"{where}: a check that lets each request in when it fails")
        backends = check["http"].get("backendRefs") or []
        if [(b.get("kind", "Service"), b.get("name"), b.get("namespace")) for b in backends] != [
                ("Service", "oauth2-proxy", "auth")]:
            raise Unread(f"{where}: a check of another server")
        path, _, query = (check["http"].get("pathOverride") or "").partition("?")
        return session_rule(where, path, query, CHECK_200)
    raise Unread(f"{where}: a form of a rule that is not one of the four")


def policies(docs: list[dict], faults: list[str]) -> dict[tuple[str, str], list[str]]:
    """The rules that each target gets, by (kind, namespace/name)."""
    known = {(d["kind"], key(d)) for d in docs if d["kind"] in (ROUTE, GATEWAY)}
    out: dict[tuple[str, str], list[str]] = {}
    for d in docs:
        if d["kind"] != POLICY:
            continue
        where, spec = f"SecurityPolicy {key(d)}", d["spec"]
        refs = [*(spec.get("targetRefs") or []), *([spec["targetRef"]] if spec.get("targetRef") else [])]
        try:
            if not refs or spec.get("targetSelectors") or any("sectionName" in r for r in refs):
                raise Unread(f"{where}: targets that are not whole objects by name")
            rule = policy_rule(where, spec)
        except Unread as fault:
            faults.append(str(fault))
            rule = "not read"
        for ref in refs:
            target = (ref["kind"], f"{d['metadata']['namespace']}/{ref['name']}")
            if target not in known:
                faults.append(f"{where}: its target {ref['kind']} {ref['name']} does not exist")
            out.setdefault(target, []).append(rule)
    return out


def key(doc: dict) -> str:
    return f"{doc['metadata'].get('namespace')}/{doc['metadata']['name']}"


def read(docs, sign_in: set) -> Site:
    """The routes of the objects of a site."""
    site, docs = Site(), list(docs)
    ingresses, served = [], set()
    for d in docs:
        if d["kind"] in OTHER_ROUTES:
            site.faults.append(f"{d['kind']} {key(d)}: a kind of route that this test does not read")
        if d["kind"] == INGRESS:
            ingresses.append((key(d), d["spec"].get("ingressClassName"), d["metadata"].get("annotations") or {}))
        if d["kind"] != RELEASE:
            continue
        chart = ((d["spec"].get("chart") or {}).get("spec") or {}).get("chart")
        if chart == "ingress-nginx":
            # "nginx" is the default name of the chart.
            served.add(d["spec"]["values"]["controller"]["ingressClassResource"].get("name", "nginx"))
            continue
        space = d["spec"].get("targetNamespace") or d["metadata"].get("namespace")
        try:
            for kind, name, part in helm_routes(d):
                if kind == ROUTE:
                    docs.append({"kind": ROUTE, "metadata": {"namespace": space, "name": name}, "spec": part})
                else:
                    ingresses.append((f"{space}/{name}", part.get("className") or part.get("ingressClassName"),
                                      part.get("annotations") or {}))
        except Unread as fault:
            site.faults.append(str(fault))
    for route, ingress_class, notes in ingresses:
        try:
            rule = ingress_rule(f"Ingress {route}", notes, sign_in)
        except Unread as fault:
            site.faults.append(str(fault))
            rule = "not read"
        if not ingress_class:
            site.faults.append(f"Ingress {route}: no class")
        if ingress_class in served:
            site.routes.setdefault(route, set()).add(rule)
        else:
            site.unserved[route] = rule
    rules = policies(docs, site.faults)
    for d in docs:
        if d["kind"] not in (ROUTE, GATEWAY):
            continue
        found = rules.get((d["kind"], key(d)), [])
        if len(found) > 1:
            site.faults.append(f"{d['kind']} {key(d)}: {len(found)} policies, and one is permitted")
        if d["kind"] == ROUTE:
            site.routes.setdefault(key(d), set()).update(found or [REFUSED])
        elif found != [CLOSED]:
            site.faults.append(f"Gateway {key(d)}: it needs one policy, and that one refuses each request")
    refused = {}
    for d in docs:
        if d["kind"] == ROUTE and not rules.get((ROUTE, key(d))):
            for parent in d["spec"].get("parentRefs") or [{}]:
                refused.setdefault((parent.get("namespace"), parent.get("name")), []).append(key(d))
    site.faults += [f"HTTPRoute {', '.join(names)}: more than one route of a Gateway with no policy"
                    for names in refused.values() if len(names) > 1]
    return site


def sign_in_servers(site: str) -> set:
    """The sign-in server by its Service, and by the address that the settings
    of the site give it."""
    other = settings(site).get("OAUTH2_PROXY_URL")
    return {SIGN_IN} | ({server(other)} if other else set())


# --- the rule list


class Rows(yaml.SafeLoader):
    """YAML that refuses a key that is there twice: the second row of a route
    would hide the first."""


def no_twins(loader, node):
    keys = [loader.construct_object(k) for k, _ in node.value]
    twins = {k for k in keys if keys.count(k) > 1}
    if twins:
        raise Unread(f"two rows for {', '.join(map(str, sorted(twins)))}")
    return loader.construct_mapping(node, deep=True)


Rows.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, no_twins)


def rows(text: str) -> dict[str, dict[str, str]]:
    """The rule of each route, by site and namespace/name."""
    found = yaml.load(text, Loader=Rows)
    out = {}
    for site, spaces in found.items():
        out[site] = {f"{space}/{name}": rule for space, names in spaces.items() for name, rule in names.items()}
        for route, rule in out[site].items():
            if not isinstance(rule, str) or not A_RULE.fullmatch(rule):
                raise Unread(f"{site} {route}: this is not a rule of the list")
    return out


def faults(site: Site, listed: dict[str, str]) -> list[str]:
    """What differs between the routes of a site and its rows."""
    out = list(site.faults)
    for route in sorted(set(site.routes) | set(listed)):
        found = site.routes.get(route)
        if found is None:
            out.append(f"{route}: a row, and no route")
        elif route not in listed:
            out.append(f"{route}: a route, and no row")
        elif found != {listed[route]}:
            out.append(f"{route}: the list says {listed[route]}, and git says {', '.join(sorted(found))}")
    return out
