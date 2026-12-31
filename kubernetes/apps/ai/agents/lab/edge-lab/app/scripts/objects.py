"""The objects that the lab puts in the private API server of its pod. They
never reach a real cluster. Hosts, groups and names are made up."""

import base64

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
# The certificate of the edge names two hosts and a wildcard.
TLS_HOSTS = ["one.tls.lab.test", "two.tls.lab.test", "*.wild.lab.test"]
BACKEND_HOST = "echo-tls.lab.test"
SLOW = 120  # Seconds that a route with a slow answer may take.
# A closed path that ignores letter case. Envoy compares the whole path, with no
# query, after it has tidied dots, double slashes and encoded slashes.
CLOSED_NARROW = "(?i)/closed(/.*)?"
# The same, and what follows the name after ";" or "%", a first segment that is
# only a parameter, and any path with an encoded percent sign.
CLOSED_WIDE = "(?i)(/;[^/]*)*/closed([/;%].*)?|.*%25.*"

# Envoy Gateway only. The check answers 401 without a session, and only a
# script can put the escaped URL of the request in the redirect.
LUA = """
function envoy_on_request(handle)
  local headers = handle:headers()
  local url = (headers:get("x-forwarded-proto") or "http") .. "://" .. (headers:get(":authority") or "") .. (headers:get(":path") or "/")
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
        *service("echo-tls", 9443, address),
        *service("signin", 4181, address),
        # The second sign-in server, with no relay in front.
        *service("signin2", 4184, address),
    ]


def tls_secret(name, certificate, key):
    data = {"tls.crt": base64.b64encode(certificate.encode()).decode()}
    data["tls.key"] = base64.b64encode(key.encode()).decode()
    return obj("v1", "Secret", name, "lab", type="kubernetes.io/tls", data=data)


def ingress(name, host, path, annotations, to="echo", secret=None, kind="Prefix"):
    hosts = [host] if isinstance(host, str) else host
    backend = {"service": {"name": to, "port": {"name": "http"}}}
    http = {"paths": [{"path": path, "pathType": kind, "backend": backend}]}
    spec = {"ingressClassName": "nginx", "rules": [{"host": each, "http": http} for each in hosts]}
    if secret:
        spec["tls"] = [{"hosts": hosts, "secretName": secret}]
    item = obj("networking.k8s.io/v1", "Ingress", name, "lab", spec=spec)
    item["metadata"]["annotations"] = {f"nginx.ingress.kubernetes.io/{key}": val for key, val in annotations.items()}
    return item


def ingress_objects(address):
    """For ingress-nginx."""

    def signin(check, port=4181):
        return {
            "auth-url": f"http://{address}:{port}{check}",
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
        ingress("tls", TLS_HOSTS, "/", signin(CHECK_LAB_A), secret="edge-tls"),
        ingress("secure", "secure.lab.test", "/", {"backend-protocol": "HTTPS"}, to="echo-tls"),
        # The same rules with the second sign-in server, which has no api_routes.
        ingress("app2", "app2.lab.test", "/", signin(CHECK_LAB_A, 4184)),
        ingress("any2", "any2.lab.test", "/", signin(CHECK, 4184)),
        ingress("signin", "oauth2.lab.test", "/", {}, to="signin"),
        ingress("signin2", "oauth22.lab.test", "/", {}, to="signin2"),
        ingress(
            "load",
            "load.lab.test",
            "/",
            signin(CHECK_LAB_A, 4184) | {"proxy-read-timeout": str(SLOW), "proxy-send-timeout": str(SLOW)},
        ),
        # One host with two rules and a rewrite. The longest expression comes
        # first. Only the first rule has the sign-in check.
        ingress(
            "shop-admin",
            "shop.lab.test",
            "/shop/api/admin(/|$)(.*)",
            signin(CHECK_LAB_A) | {"use-regex": "true", "rewrite-target": "/admin/$2"},
            kind="ImplementationSpecific",
        ),
        ingress(
            "shop",
            "shop.lab.test",
            "/shop/api(/|$)(.*)",
            {"use-regex": "true", "rewrite-target": "/$2"},
            kind="ImplementationSpecific",
        ),
    ]


def route(name, host, path, filters=None, match="PathPrefix", listener="http", to=("echo", 9000), **rest):
    rule = {"matches": [{"path": {"type": match, "value": path}}], **rest}
    if to:
        rule["backendRefs"] = [{"name": to[0], "port": to[1]}]
    if filters:
        rule["filters"] = filters
    hosts = [host] if isinstance(host, str) else host
    spec = {"parentRefs": [{"name": "edge", "sectionName": listener}], "hostnames": hosts, "rules": [rule]}
    return obj(f"{GATEWAY_GROUP}/v1", "HTTPRoute", name, "lab", spec=spec)


def targets(*names):
    return [{"group": GATEWAY_GROUP, "kind": "HTTPRoute", "name": name} for name in names]


def envoy_policy(kind, name, spec):
    return obj(f"{ENVOY_GROUP}/v1alpha1", kind, name, "lab", spec=spec)


def check_policy(name, path, to=("signin", 4181)):
    """The sign-in check of one route. Set-Cookie goes along as a request
    header, for the response header rule of the route (renewed below)."""
    http = {
        "backendRefs": [{"name": to[0], "port": to[1]}],
        "pathOverride": path,
        "headersToBackend": [*IDENTITY, "Set-Cookie"],
    }
    # 503: a check that fails is not the same as a refusal (403).
    check = {"http": http, "headersToExtAuth": ["cookie"], "failOpen": False, "statusOnError": 503}
    return envoy_policy("SecurityPolicy", name, {"targetRefs": targets(name), "extAuth": check})


RENEWED = {
    "type": "ResponseHeaderModifier",
    "responseHeaderModifier": {"add": [{"name": "Set-Cookie", "value": "%REQ(Set-Cookie)%"}]},
}


def rewrite(prefix):
    return {"type": "URLRewrite", "urlRewrite": {"path": {"type": "ReplacePrefixMatch", "replacePrefixMatch": prefix}}}


def deny(name, *names):
    return envoy_policy(
        "SecurityPolicy", name, {"targetRefs": targets(*names), "authorization": {"defaultAction": "Deny"}}
    )


def lua_policy(name, script, *names):
    return envoy_policy(
        "EnvoyExtensionPolicy", name, {"targetRefs": targets(*names), "lua": [{"type": "Inline", "inline": script}]}
    )


BROKEN = (
    "all-good",
    "no-policy",
    "policy-no-such-service",
    "policy-wrong-target",
    "lua-syntax-error",
    "lua-runtime-error",
    "lua-missing",
)


def broken(name):
    """The objects of one broken part. Each case leaves out or breaks one part
    of the sign-in rule. They go in one at a time, after the steps that count."""
    base = route(name, f"{name}.broken.lab.test", "/", [RENEWED])
    good, script = check_policy(name, CHECK_200_LAB_A), lua_policy(name, LUA, name)
    wrong_target = check_policy(name, CHECK_200_LAB_A)
    wrong_target["spec"]["targetRefs"] = targets(f"{name}-typo")
    # An error at the time of a request: the check of Envoy Gateway on the
    # script does not see it.
    first = "  local headers = handle:headers()\n"
    late = LUA.replace(first, first + '  if headers:get(":path") == "/break" then\n    error("on purpose")\n  end\n')
    cases = {
        "all-good": [good, script],
        "no-policy": [script],
        "policy-no-such-service": [check_policy(name, CHECK_200_LAB_A, ("absent", 4181)), script],
        "policy-wrong-target": [wrong_target, script],
        "lua-syntax-error": [good, lua_policy(name, "function envoy_on_request(handle) this is no lua", name)],
        "lua-runtime-error": [good, lua_policy(name, late, name)],
        "lua-missing": [good],
    }
    return [base, *cases[name]]


def envoy_objects(ca):
    """For Envoy Gateway: the same rules, written its own way. ca: the
    self-signed certificate of the HTTPS backend."""
    renewed = RENEWED
    parameters = {"group": ENVOY_GROUP, "kind": "EnvoyProxy", "name": "edge", "namespace": "envoy-gateway-system"}
    secret = {"mode": "Terminate", "certificateRefs": [{"kind": "Secret", "name": "edge-tls"}]}
    listeners = [
        {"name": "http", "protocol": "HTTP", "port": 8888},
        {"name": "https", "protocol": "HTTPS", "port": 8443, "tls": secret},
    ]
    to_https = {"type": "RequestRedirect", "requestRedirect": {"scheme": "https", "statusCode": 301}}
    backend = {
        "targetRefs": [{"group": "", "kind": "Service", "name": "echo-tls"}],
        "validation": {
            "caCertificateRefs": [{"group": "", "kind": "ConfigMap", "name": "echo-ca"}],
            "hostname": BACKEND_HOST,
        },
    }
    second = ("signin2", 4184)
    order = [{"name": "envoy.filters.http.lua", "before": "envoy.filters.http.ext_authz"}]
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
        obj(f"{GATEWAY_GROUP}/v1", "Gateway", "edge", "lab", spec={"gatewayClassName": "edge", "listeners": listeners}),
        envoy_policy("ClientTrafficPolicy", "edge", {"targetRefs": [gateway], "tls": {"minVersion": "1.2"}, **early}),
        route("plain", "plain.lab.test", "/"),
        route("app", "app.lab.test", "/", [renewed]),
        check_policy("app", CHECK_200_LAB_A),
        route("any", "any.lab.test", "/", [renewed]),
        check_policy("any", CHECK_200),
        lua_policy("signin", LUA, "app", "any", "tls", "load", "case", "shop-admin"),
        route("closed", "app.lab.test", "/closed"),
        deny("closed", "closed"),
        route("tls", TLS_HOSTS, "/", [renewed], listener="https"),
        check_policy("tls", CHECK_200_LAB_A),
        route("to-https", TLS_HOSTS, "/", [to_https], to=None),
        route("secure", "secure.lab.test", "/", to=("echo-tls", 9443)),
        obj("v1", "ConfigMap", "echo-ca", "lab", data={"ca.crt": ca}),
        obj(f"{GATEWAY_GROUP}/v1", "BackendTLSPolicy", "echo-tls", "lab", spec=backend),
        route("load", "load.lab.test", "/", [renewed], timeouts={"request": f"{SLOW}s"}),
        check_policy("load", CHECK_200_LAB_A, second),
        route("case", ["narrow.lab.test", "wide.lab.test"], "/", [renewed]),
        check_policy("case", CHECK_200_LAB_A),
        route("narrow", "narrow.lab.test", CLOSED_NARROW, match="RegularExpression"),
        route("wide", "wide.lab.test", CLOSED_WIDE, match="RegularExpression"),
        deny("case-closed", "narrow", "wide"),
        # One host with two rules and a rewrite. The longest prefix comes first.
        # Only the first rule has the sign-in check.
        route("shop-admin", "shop.lab.test", "/shop/api/admin", [renewed, rewrite("/admin")]),
        check_policy("shop-admin", CHECK_200_LAB_A),
        route("shop", "shop.lab.test", "/shop/api", [rewrite("/")]),
    ]
