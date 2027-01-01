"""Each route of the internal Gateway does what the Ingress of its name does.

Both sites are built from git the way Flux builds them. The test compares the
hosts, the paths, the Service and its port, the idle time, plain HTTP, the
headers of the sign-in and the HTTPS to the app. The access rule is in
test_edge_routes.py. A network policy that admits the internal controller must
admit the proxies of the Gateway too, and the sign-in server must permit the
check of each namespace that asks it. The tests with a planted fault show that
each kind of difference fails. No message names a host.
"""

import copy
from concurrent.futures import ThreadPoolExecutor
from functools import cache

import edge_routes
import pytest
from edge_routes import NGINX, ROOT, SITES, classlist

# The namespaces whose internal Ingresses have no route yet.
WAITING = {"agents-household", "agents-infra", "agents-lab", "auth", "home-automation", "media", "monitoring", "networking", "production", "security", "selfhosted", "ski-dev", "ski-planner"}
KINDS = ("Ingress", "HelmRelease", "Service", "HTTPRoute", "SecurityPolicy", "BackendTrafficPolicy", "BackendTLSPolicy",
         "ReferenceGrant", "NetworkPolicy", "CiliumNetworkPolicy")
# The route folders of the apps. A test route of the Gateway itself is in none.
FOLDERS = {p.parent.name for p in (ROOT / "kubernetes/apps").rglob("routes/*/httproute.yaml")}
CLASS = "nginx-internal"
LABEL = "edge.home.arpa/gateway"
# The settings of an Ingress that this test reads, and the ones that the rule
# list or the policy of the Gateway covers.
COMPARED = {"auth-response-headers", "backend-protocol", "proxy-read-timeout", "ssl-redirect", "use-regex"}
COVERED = {"auth-url", "auth-signin", "denylist-source-range", "proxy-body-size", "proxy-buffer-size",
           "proxy-buffers-number", "proxy-send-timeout", "service-upstream"}
# The Service and the port of the charts with one Ingress of their own form.
CHART_SERVICES = {"grafana": ("grafana", 80), "hajimari": ("hajimari", 3000), "oauth2-proxy": ("oauth2-proxy", 80),
                  "kube-prometheus-stack": ("kube-prometheus-stack-prometheus", 9090),
                  "prometheus-blackbox-exporter": ("blackbox-exporter", 9115)}
# A Service that an operator or another Kustomization makes, by its port name.
OTHER_PORTS = {("security", "dashboard", "dashboard"): 443}


def chart_backend(release, path):
    """The Service and the port of a path in the values of a chart."""
    spec, name = release["spec"], release["metadata"]["name"]
    chart = ((spec.get("chart") or {}).get("spec") or {}).get("chart") or (spec.get("chartRef") or {}).get("name")
    if chart != "app-template":
        return CHART_SERVICES[chart]
    values = spec["values"]
    services = {k: v for k, v in values["service"].items() if v.get("enabled", True)}
    key = path["service"]["identifier"]
    base = spec.get("releaseName") or name
    alone = len(services) == 1 or services[key].get("primary")
    return base if alone else f"{base}-{key}", services[key]["ports"][path["service"]["port"]]["port"]


def ingresses(docs):
    """(namespace, name) to the annotations, the hosts with their paths, and TLS."""
    found, ports = {}, dict(OTHER_PORTS)
    for doc in docs:
        if doc["kind"] == "Service":
            for port in doc["spec"]["ports"]:
                ports[doc["metadata"]["namespace"], doc["metadata"]["name"], port.get("name")] = port["port"]
    for doc in docs:
        space = doc["metadata"].get("namespace")
        if doc["kind"] == "Ingress" and doc["spec"].get("ingressClassName") == CLASS:
            hosts = {}
            for rule in doc["spec"]["rules"]:
                for path in rule["http"]["paths"]:
                    service = path["backend"]["service"]
                    port = service["port"].get("number") or ports[space, service["name"], service["port"]["name"]]
                    hosts.setdefault(rule["host"], []).append((path["pathType"], path["path"], service["name"], port))
            found[space, doc["metadata"]["name"]] = (doc["metadata"].get("annotations") or {}, hosts,
                                                     bool(doc["spec"].get("tls")))
        elif doc["kind"] == "HelmRelease":
            for kind, name, part in edge_routes.helm_routes(doc):
                if kind != "Ingress" or CLASS not in (part.get("className"), part.get("ingressClassName")):
                    continue
                hosts = {}
                for host in part["hosts"]:
                    text = host if isinstance(host, str) else host["host"]
                    paths = [{"path": "/"}] if isinstance(host, str) else host.get("paths") or [{"path": "/"}]
                    hosts[text.replace("{{ .Release.Name }}", doc["metadata"]["name"])] = [
                        (path.get("pathType", "Prefix"), path["path"], *chart_backend(doc, path))
                        if isinstance(path, dict) else ("Prefix", path, *chart_backend(doc, {})) for path in paths]
                found[space, name] = part.get("annotations") or {}, hosts, bool(part.get("tls"))
    return found


def wanted(ingress):
    """What a route must do to do the same as this Ingress."""
    notes, hosts, tls = ingress
    notes = {k.removeprefix(NGINX): v for k, v in notes.items() if k.startswith(NGINX)}
    assert set(notes) <= COMPARED | COVERED, sorted(set(notes) - COMPARED - COVERED)
    assert notes.get("proxy-send-timeout") == notes.get("proxy-read-timeout") or "proxy-send-timeout" not in notes
    (paths,) = {tuple(p) for p in hosts.values()}
    # The controller matches a regular expression from the start, in any case.
    words = notes.get("use-regex") == "true"
    rules = [("Exact", path, *to) if kind == "Exact" else
             ("RegularExpression", f"(?i){path}.*", *to) if words and path != "/" else ("PathPrefix", path, *to)
             for kind, path, *to in paths]
    check = notes.get("auth-url") not in (None, edge_routes.ALWAYS_YES)
    answer = [h.strip() for h in notes.get("auth-response-headers", "").split(",") if h.strip()]
    idle = notes.get("proxy-read-timeout")
    return {"hosts": sorted(hosts), "rules": sorted(rules), "idle": f"{idle}s" if idle else None,
            "plain HTTP": not tls or notes.get("ssl-redirect") == "false",
            "headers of the check": sorted(answer) if check else None,
            "no Authorization": not check and "Authorization" in answer,
            "HTTPS to the app": notes.get("backend-protocol") == "HTTPS"}


def done(docs):
    """What the route with these objects does."""
    route = docs["HTTPRoute"]["spec"]
    rules, removed = [], set()
    for rule in route["rules"]:
        (match,), (to,) = rule["matches"], rule["backendRefs"]
        rules.append((match["path"]["type"], match["path"]["value"], to["name"], to["port"]))
        removed.add(tuple(h for f in rule["filters"] for h in f.get("requestHeaderModifier", {}).get("remove", [])))
    check = docs["SecurityPolicy"]["spec"].get("extAuth")
    traffic = docs.get("BackendTrafficPolicy", {"spec": {"mergeType": "StrategicMerge", "timeout": {
        "http": {"streamIdleTimeout": None}}}})["spec"]
    assert traffic["mergeType"] == "StrategicMerge"
    (parent,) = route["parentRefs"]
    return {"hosts": sorted(route["hostnames"]), "rules": sorted(rules),
            "idle": traffic["timeout"]["http"]["streamIdleTimeout"], "plain HTTP": "sectionName" not in parent,
            "headers of the check": sorted(set(check["http"]["headersToBackend"]) - {"Set-Cookie"}) if check else None,
            "no Authorization": removed == {("Authorization",)}, "HTTPS to the app": "BackendTLSPolicy" in docs}


def routes(docs):
    """(namespace, name) to the objects of each route of the internal Gateway, by kind."""
    found = {}
    for doc in docs:
        if (doc["metadata"].get("labels") or {}).get(LABEL) == "internal" and doc["route"]:
            found.setdefault((doc["metadata"]["namespace"], doc["metadata"]["name"]), {})[doc["kind"]] = doc
    return found


def peers(rule):
    """The clusters whose controller, and whose proxies, a rule of a network policy admits."""
    old, new = [], []
    for peer in [*rule.get("from", []), *rule.get("fromEndpoints", [])]:
        labels = {**((peer.get("namespaceSelector") or {}).get("matchLabels") or {}),
                  **((peer.get("podSelector") or {}).get("matchLabels") or {}), **(peer.get("matchLabels") or {})}
        labels = {k.removeprefix("k8s:"): v for k, v in labels.items()}
        space = labels.get("io.kubernetes.pod.namespace") or labels.get("kubernetes.io/metadata.name")
        cluster = labels.get("io.cilium.k8s.policy.cluster")
        if labels.get("app.kubernetes.io/instance") == "ingress-nginx-internal":
            old.append((space, cluster))
        if labels.get("gateway.envoyproxy.io/owning-gateway-name") == "internal":
            assert labels["app.kubernetes.io/name"] == "envoy" and labels["app.kubernetes.io/component"] == "proxy"
            new.append((space, cluster))
    return sorted(old, key=str), sorted(new, key=str)


def faults(docs, waiting):
    """What is wrong, as namespace/name with the kind of the difference."""
    old, new = ingresses(docs), routes(docs)
    found = [f"{space}/{name}: no route" for space, name in old if space not in waiting and (space, name) not in new]
    found += [f"{space}/{name}: a route, and the namespace waits" for space, name in new if space in waiting]
    for key, parts in new.items():
        if key not in old:
            found.append(f"{'/'.join(key)}: no Ingress")
            continue
        want, have = wanted(old[key]), done(parts)
        found += [f"{'/'.join(key)}: {k}" for k in want if want[k] != have[k]]
    for doc in docs:
        space = doc["metadata"].get("namespace")
        if doc["kind"] in ("NetworkPolicy", "CiliumNetworkPolicy") and space not in waiting:
            for rule in (doc.get("spec") or {}).get("ingress") or []:
                was, now = peers(rule)
                if was != now:
                    found.append(f"{space}/{doc['metadata']['name']}: the proxies of the Gateway")
    asking = {d["metadata"]["namespace"] for d in docs if d["kind"] == "SecurityPolicy" and "extAuth" in d["spec"]}
    granted = {f["namespace"] for d in docs if d["kind"] == "ReferenceGrant" and d["metadata"]["namespace"] == "auth"
               and "oauth2-proxy" in [to.get("name") for to in d["spec"]["to"]] for f in d["spec"]["from"]}
    found += [f"{space}: the grant of the sign-in server" for space in sorted(asking ^ granted)]
    return sorted(found)


@cache
def built(site):
    values = edge_routes.settings(site)
    # The apex: cluster-settings.yaml has the internal domain under this name,
    # and the Secret of the site has the real value.
    values["SECRET_DOMAIN"] = values["INTERNAL_DOMAIN"].removeprefix("internal.")
    given, children = edge_routes.parent_patches(site), list(classlist.walk(site).values())
    for child in children:
        child.doc["spec"]["patches"] = given.get(child.doc["metadata"]["name"], child.doc["spec"].get("patches"))
    with ThreadPoolExecutor(4) as pool:
        docs = [d for some in pool.map(lambda c: edge_routes.flux_build(c, values, KINDS), children) for d in some]
    return [d | {"route": d["metadata"]["name"] in FOLDERS} for d in docs]


@pytest.mark.parametrize("site", SITES)
def test_each_route_does_what_its_ingress_does(site):
    assert faults(built(site), WAITING) == []


def test_there_are_routes():
    assert any(routes(built(site)) for site in SITES)


def test_a_namespace_that_waits_has_an_ingress():
    assert WAITING <= {space for site in SITES for space, _ in ingresses(built(site))}


def spec(docs, kind, name):
    (doc,) = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name and d["route"]]
    return doc["spec"]


def no_host(docs):
    spec(docs, "HTTPRoute", "hajimari")["hostnames"].pop()


def other_path(docs):
    spec(docs, "HTTPRoute", "hajimari")["rules"][0]["matches"][0]["path"]["value"] = "/other"


def other_port(docs):
    spec(docs, "HTTPRoute", "hajimari")["rules"][0]["backendRefs"][0]["port"] += 1


def other_service(docs):
    spec(docs, "HTTPRoute", "hajimari")["rules"][0]["backendRefs"][0]["name"] = "other"


def plain_http(docs):
    del spec(docs, "HTTPRoute", "hajimari")["parentRefs"][0]["sectionName"]


def no_authorization(docs):
    filters = spec(docs, "HTTPRoute", "hajimari")["rules"][0]["filters"]
    filters[0]["requestHeaderModifier"]["remove"] = ["Authorization"]


def a_check(docs):
    spec(docs, "SecurityPolicy", "hajimari")["extAuth"] = {"http": {"headersToBackend": ["Set-Cookie"]}}


def an_idle_time(docs):
    docs.append({"kind": "BackendTrafficPolicy", "route": True, "metadata": {
        "name": "hajimari", "namespace": "default", "labels": {LABEL: "internal"}},
        "spec": {"mergeType": "StrategicMerge", "timeout": {"http": {"streamIdleTimeout": "5s"}}}})


def https_to_the_app(docs):
    docs.append({"kind": "BackendTLSPolicy", "route": True, "metadata": {
        "name": "hajimari", "namespace": "default", "labels": {LABEL: "internal"}}, "spec": {}})


def no_route(docs):
    docs[:] = [d for d in docs if d["metadata"]["name"] != "hajimari" or d["kind"] == "HelmRelease"]


def no_ingress(docs):
    docs[:] = [d for d in docs if d["metadata"]["name"] != "hajimari" or d["kind"] != "HelmRelease"]


def a_policy_with_the_controller_alone(docs):
    docs.append({"kind": "NetworkPolicy", "route": False, "metadata": {"name": "planted", "namespace": "default"},
                 "spec": {"ingress": [{"from": [{"podSelector": {"matchLabels": {
                     "app.kubernetes.io/instance": "ingress-nginx-internal"}}}]}]}})


@pytest.mark.parametrize(("change", "found"), [
    (no_host, {"default/hajimari: hosts"}),
    (other_path, {"default/hajimari: rules"}),
    (other_port, {"default/hajimari: rules"}),
    (other_service, {"default/hajimari: rules"}),
    (plain_http, {"default/hajimari: plain HTTP"}),
    (no_authorization, {"default/hajimari: no Authorization"}),
    (a_check, {"default/hajimari: headers of the check", "default: the grant of the sign-in server"}),
    (an_idle_time, {"default/hajimari: idle"}),
    (https_to_the_app, {"default/hajimari: HTTPS to the app"}),
    (no_route, {"default/hajimari: no route"}),
    (no_ingress, {"default/hajimari: no Ingress"}),
    (a_policy_with_the_controller_alone, {"default/planted: the proxies of the Gateway"}),
], ids=lambda v: getattr(v, "__name__", ""))
def test_a_planted_fault_fails(change, found):
    docs = copy.deepcopy(built("wsl"))
    change(docs)
    assert set(faults(docs, WAITING)) == found
