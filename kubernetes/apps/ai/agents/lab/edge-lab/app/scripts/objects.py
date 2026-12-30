"""The objects that the lab puts in the private API server of its pod. They
never reach a real cluster. Hosts, groups and names are made up."""

SIGNIN = "http://oauth2.lab.test/oauth2/start"
IDENTITY = ["X-Auth-Request-Email", "X-Auth-Request-User", "X-Auth-Request-Groups"]
CHECK = "/oauth2/auth"
CHECK_LAB_A = f"{CHECK}?allowed_groups=lab-a"
# Envoy lets a request through on a 200 only, and CHECK answers 202. "/" of
# oauth2-proxy makes the same check and answers 200.
CHECK_200 = "/"
CHECK_200_LAB_A = f"{CHECK_200}?allowed_groups=lab-a"
GATEWAY_GROUP = "gateway.networking.k8s.io"
ENVOY_GROUP = "gateway.envoyproxy.io"
TRAEFIK_GROUP = "traefik.io"

# Envoy Gateway only. The check answers 401 without a session, and only a
# script can put the escaped URL of the request in the redirect.
LUA = """
function envoy_on_request(handle)
  local headers = handle:headers()
  local url = "http://" .. (headers:get(":authority") or "") .. (headers:get(":path") or "/")
  handle:streamInfo():dynamicMetadata():set("lab.signin", "url", url)
end

function envoy_on_response(handle)
  if handle:headers():get(":status") ~= "401" then
    return
  end
  local saved = handle:streamInfo():dynamicMetadata():get("lab.signin")
  if not saved then
    return
  end
  local back = string.gsub(saved["url"] or "", "[^%w%-%._~]", function(c)
    return string.format("%%%02X", string.byte(c))
  end)
  handle:headers():replace(":status", "302")
  handle:headers():replace("location", "@SIGNIN@?rd=" .. back)
end
""".replace("@SIGNIN@", SIGNIN)


def obj(api, kind, name, namespace=None, **rest):
    meta = {"name": name}
    if namespace:
        meta["namespace"] = namespace
    return {"apiVersion": api, "kind": kind, "metadata": meta, **rest}


def service(name, port, address):
    """A Service and its EndpointSlice: no controller makes one here."""
    ports = [{"name": "http", "port": port, "protocol": "TCP"}]
    items = obj(
        "discovery.k8s.io/v1",
        "EndpointSlice",
        name,
        "lab",
        addressType="IPv4",
        endpoints=[{"addresses": [address], "conditions": {"ready": True}}],
        ports=ports,
    )
    items["metadata"]["labels"] = {"kubernetes.io/service-name": name}
    return [obj("v1", "Service", name, "lab", spec={"ports": ports}), items]


def common(address):
    return [
        obj("v1", "Namespace", "lab"),
        *service("echo", 9000, address),
        *service("signin", 4181, address),
    ]


def ingress(name, host, path, annotations):
    backend = {"service": {"name": "echo", "port": {"name": "http"}}}
    rule = {"host": host, "http": {"paths": [{"path": path, "pathType": "Prefix", "backend": backend}]}}
    item = obj("networking.k8s.io/v1", "Ingress", name, "lab", spec={"ingressClassName": "nginx", "rules": [rule]})
    item["metadata"]["annotations"] = {f"nginx.ingress.kubernetes.io/{key}": val for key, val in annotations.items()}
    return item


def ingress_objects(address):
    """For ingress-nginx and for Traefik: the same Ingress objects."""

    def signin(check):
        return {
            "auth-url": f"http://{address}:4181{check}",
            "auth-signin": f"{SIGNIN}?rd=$scheme://$host$escaped_request_uri",
            "auth-response-headers": ",".join(IDENTITY),
            "proxy-buffer-size": "16k",
            "proxy-buffers-number": "8",
        }

    controller = {"controller": "k8s.io/ingress-nginx"}
    pod = {"containers": [{"name": "controller", "image": "lab.invalid/none"}]}
    settings = {"worker-processes": "1", "use-forwarded-headers": "true", "proxy-real-ip-cidr": "10.0.0.0/8"}
    settings |= {"allow-snippet-annotations": "false", "annotations-risk-level": "High"}
    return [
        obj("networking.k8s.io/v1", "IngressClass", "nginx", spec=controller),
        # ingress-nginx reads its own Pod object and its ConfigMap.
        obj("v1", "Pod", "edge", "lab", spec=pod),
        obj("v1", "ConfigMap", "edge", "lab", data=settings),
        ingress("plain", "plain.lab.test", "/", {}),
        ingress("app", "app.lab.test", "/", signin(CHECK_LAB_A)),
        ingress("any", "any.lab.test", "/", signin(CHECK)),
        # An address of the documentation range, so no client has it. nginx takes
        # 255.255.255.255 for an address that it can not read.
        ingress("closed", "app.lab.test", "/closed", {"allowlist-source-range": "192.0.2.1/32"}),
        ingress("shut", "app.lab.test", "/shut", {"denylist-source-range": "0.0.0.0/0,::/0"}),
    ]


def route(name, host, path, filters=None, match="PathPrefix"):
    rule = {
        "matches": [{"path": {"type": match, "value": path}}],
        "backendRefs": [{"name": "echo", "port": 9000}],
    }
    if filters:
        rule["filters"] = filters
    spec = {"parentRefs": [{"name": "edge"}], "hostnames": [host], "rules": [rule]}
    return obj(f"{GATEWAY_GROUP}/v1", "HTTPRoute", name, "lab", spec=spec)


def targets(*names):
    return [{"group": GATEWAY_GROUP, "kind": "HTTPRoute", "name": name} for name in names]


def envoy_policy(kind, name, spec):
    return obj(f"{ENVOY_GROUP}/v1alpha1", kind, name, "lab", spec=spec)


def check_policy(name, path):
    """The sign-in check of one route. Set-Cookie goes along as a request
    header, for the response header rule of the route (renewed below)."""
    http = {
        "backendRefs": [{"name": "signin", "port": 4181}],
        "pathOverride": path,
        "headersToBackend": [*IDENTITY, "Set-Cookie"],
    }
    # 503: a check that fails is not the same as a refusal (403).
    check = {"http": http, "headersToExtAuth": ["cookie"], "failOpen": False, "statusOnError": 503}
    return envoy_policy("SecurityPolicy", name, {"targetRefs": targets(name), "extAuth": check})


def envoy_objects(_address):
    """For Envoy Gateway: the same rules, written its own way."""
    renewed = {
        "type": "ResponseHeaderModifier",
        "responseHeaderModifier": {"add": [{"name": "Set-Cookie", "value": "%REQ(Set-Cookie)%"}]},
    }
    parameters = {"group": ENVOY_GROUP, "kind": "EnvoyProxy", "name": "edge", "namespace": "envoy-gateway-system"}
    listener = {"name": "http", "protocol": "HTTP", "port": 8888}
    order = [{"name": "envoy.filters.http.lua", "before": "envoy.filters.http.ext_authz"}]
    script = {"targetRefs": targets("app", "any"), "lua": [{"type": "Inline", "inline": LUA}]}
    early = {"headers": {"earlyRequestHeaders": {"remove": [*IDENTITY, "Set-Cookie"]}}}
    gateway = {"group": GATEWAY_GROUP, "kind": "Gateway", "name": "edge"}
    return [
        obj("v1", "Namespace", "envoy-gateway-system"),
        obj(
            f"{ENVOY_GROUP}/v1alpha1",
            "EnvoyProxy",
            "edge",
            "envoy-gateway-system",
            spec={"concurrency": 1, "filterOrder": order},
        ),
        obj(
            f"{GATEWAY_GROUP}/v1",
            "GatewayClass",
            "edge",
            spec={"controllerName": f"{ENVOY_GROUP}/gatewayclass-controller", "parametersRef": parameters},
        ),
        obj(
            f"{GATEWAY_GROUP}/v1", "Gateway", "edge", "lab", spec={"gatewayClassName": "edge", "listeners": [listener]}
        ),
        envoy_policy("ClientTrafficPolicy", "edge", {"targetRefs": [gateway], **early}),
        route("plain", "plain.lab.test", "/"),
        route("app", "app.lab.test", "/", [renewed]),
        check_policy("app", CHECK_200_LAB_A),
        route("any", "any.lab.test", "/", [renewed]),
        check_policy("any", CHECK_200),
        envoy_policy("EnvoyExtensionPolicy", "signin", script),
        route("closed", "app.lab.test", "/closed"),
        envoy_policy(
            "SecurityPolicy", "closed", {"targetRefs": targets("closed"), "authorization": {"defaultAction": "Deny"}}
        ),
    ]


def crd(plural, kind, group, version):
    """A CRD that takes any content: enough for a kind that is only watched."""
    schema = {"type": "object", "x-kubernetes-preserve-unknown-fields": True}
    names = {"plural": plural, "singular": kind.lower(), "kind": kind, "listKind": f"{kind}List"}
    served = {"name": version, "served": True, "storage": True, "schema": {"openAPIV3Schema": schema}}
    spec = {"group": group, "scope": "Namespaced", "names": names, "versions": [served]}
    item = obj("apiextensions.k8s.io/v1", "CustomResourceDefinition", f"{plural}.{group}", spec=spec)
    if group == GATEWAY_GROUP:  # The API asks for this on a group of Kubernetes.
        item["metadata"]["annotations"] = {"api-approved.kubernetes.io": "unapproved, for a test in one pod"}
    return item


def middleware(name, **spec):
    return obj(f"{TRAEFIK_GROUP}/v1alpha1", "Middleware", name, "lab", spec=spec)


def use(name):
    reference = {"group": TRAEFIK_GROUP, "kind": "Middleware", "name": name}
    return [{"type": "ExtensionRef", "extensionRef": reference}]


def traefik_objects(address):
    """For Traefik with the Gateway API and its own Middleware objects."""

    def signin(name, path):
        # The address is a URL and no Service, and this pod has no DNS. Only
        # the cookie goes to the check, beside the X-Forwarded headers that
        # Traefik sets itself. "/" of oauth2-proxy starts the sign-in.
        check = {
            "address": f"http://{address}:4181{path}",
            "trustForwardHeader": False,
            "authRequestHeaders": ["Cookie"],
            "authResponseHeaders": IDENTITY,
            "addAuthCookiesToResponse": ["_oauth2_proxy"],
        }
        return middleware(name, forwardAuth=check)

    listener = {"name": "http", "protocol": "HTTP", "port": 8888}
    # Traefik keeps an encoded slash as it is when it picks a route, so the
    # rule names both forms. It tidies dots, double slashes and letters first.
    closed = "^(/|%2F)+closed((/|%2F).*)?$"
    return [
        obj(
            f"{GATEWAY_GROUP}/v1",
            "GatewayClass",
            "edge",
            spec={"controllerName": f"{TRAEFIK_GROUP}/gateway-controller"},
        ),
        obj(
            f"{GATEWAY_GROUP}/v1", "Gateway", "edge", "lab", spec={"gatewayClassName": "edge", "listeners": [listener]}
        ),
        signin("signin-lab-a", CHECK_200_LAB_A),
        signin("signin-any", CHECK_200),
        # An address of the documentation range, so no client has it.
        middleware("closed", ipAllowList={"sourceRange": ["192.0.2.1/32"]}),
        route("plain", "plain.lab.test", "/"),
        route("app", "app.lab.test", "/", use("signin-lab-a")),
        route("any", "any.lab.test", "/", use("signin-any")),
        route("closed", "app.lab.test", closed, use("closed"), match="RegularExpression"),
    ]
