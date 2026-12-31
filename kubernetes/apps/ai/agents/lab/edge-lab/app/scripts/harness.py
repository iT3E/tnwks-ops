"""The harness of the edge proxy lab (docs/apps/agent-platform.md, "The lab").
Each command is one container of the Job:

  setup     keys, certificate and configuration, made at run time
  load      the objects of the candidate, into the private API server
  eg-envoy  Envoy Gateway only: the arguments of Envoy, from the private API
  test      the test steps

Log: 'EDGELAB candidate=<c> step=<n> result=ok|fail|skip detail=...', then
'EDGELAB candidate=<c> result=PASS|FAIL|ERROR'. ERROR: the harness failed, so
the run says nothing about the proxy, unless the detail says that the proxy
itself died. No cookie, token or key is logged.

The steps 1 to 11 check the sign-in rule. 8b, 8c and 9b are logged only. The
rules of the steps A to G, fixed before the first run:

  A  TLS. Each of two hosts and a wildcard host gives a certificate that names
     it and passes the right group, with TLS 1.2 and with TLS 1.3. TLS 1.1 gets
     no connection, from a client that proves that it can speak it. Without a
     session, and with a wrong group, the answer is that of steps 3 and 2, with
     an https return address. Plain HTTP goes to the same address on HTTPS and
     never to the app. An app on HTTPS with a self-signed certificate answers.
  B  Sessions in redis. A session is in redis, and passes. After the time of a
     refresh the issuer sees a refresh, and the cookies that a browser then
     holds still pass, twice. With redis down no request reaches the app, and
     after it the same browser passes again. ingress-nginx only: each request
     has the same result with a sign-in server that has api_routes and with
     one that has not.
  C  Load. No request fails at the lower rate: right group 200, wrong group 403,
     no session a redirect. In that time 50 WebSocket connections stay open and
     one answer that takes 65 seconds arrives. Over both rates each request at
     the app has the session of the right group and the identity from the check.
  E  Envoy Gateway only. A closed path as a regular expression that ignores
     letter case refuses (403, or 400 for a path that is no valid one) each of
     the 29 forms of 8 and 8c and each form with capital letters, with no
     request at the app. Its neighbors still pass.
  F  Two rules with a rewrite on one host. /shop/api/admin and what is below it
     has the sign-in check and goes to /admin. /shop/api has no check and goes
     to /. With no session, no form of the first path (the 29 forms of 8 and 8c
     and those with capital letters, with "admin" as the name) gives a hit on
     /admin: a request whose path, as the app decodes and cleans it, is /admin
     or starts with /admin/ (hits-whole-name). The right group does get there,
     and the open rule passes. Two wider counts are in the log only: any path
     that starts with /admin (hits), and the same in any letter case.
  G  A route with no sign-in check. None of the X-Auth-Request headers that a
     client sends reaches the app, also not with underscores. This counts for
     Envoy Gateway. For ingress-nginx it is logged only.

The run counts when the control, ingress-nginx, passes 1 to 11, A, B and C.

Logged only: B2 (the root of the sign-in host), C2 (the higher rate, times,
memory and processor), G2 (what happens to an Authorization header), D (Envoy
Gateway with a part that is broken or missing) and E2 (a shorter expression,
and the plain prefix)."""

import asyncio
import base64
import collections
import http.client
import itertools
import json
import os
import re
import secrets
import shlex
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse

import objects

WORK = os.environ.get("LAB_WORK", "/work")
CANDIDATE = os.environ.get("CANDIDATE", "none")
POD_IP = os.environ.get("POD_IP", "127.0.0.1")
EDGE_PORT = 8888
EDGE_TLS_PORT = 8443
SIGNIN_PORT = int(os.environ.get("LAB_SIGNIN_PORT", "4180"))
RELAY_PORT = 4181
SECOND_PORT = 4184
REDIS_PORT = 6379
REDIS_RELAY_PORT = 6380
XDS_PORT = 18000
ECHO_PORT = 9000
CONTROL_PORT = 4182
API_PORT = 6443
COOKIE = "_oauth2_proxy"
EVIL = "evil@lab.test"
EG_NAMESPACE = "envoy-gateway-system"
ENVOY_GATEWAY = CANDIDATE == "envoy-gateway"
CHECK_PATH = objects.CHECK_200_LAB_A if ENVOY_GATEWAY else objects.CHECK_LAB_A
CORE, APPS, NET = "api/v1", "apis/apps/v1", "apis/networking.k8s.io/v1"
GATEWAY, ENVOY = f"apis/{objects.GATEWAY_GROUP}/v1", f"apis/{objects.ENVOY_GROUP}/v1alpha1"
PATHS = {
    "Namespace": (CORE, "namespaces"),
    "Service": (CORE, "services"),
    "Pod": (CORE, "pods"),
    "ConfigMap": (CORE, "configmaps"),
    "Secret": (CORE, "secrets"),
    "Deployment": (APPS, "deployments"),
    "EndpointSlice": ("apis/discovery.k8s.io/v1", "endpointslices"),
    "Ingress": (NET, "ingresses"),
    "IngressClass": (NET, "ingressclasses"),
    "CustomResourceDefinition": ("apis/apiextensions.k8s.io/v1", "customresourcedefinitions"),
    "GatewayClass": (GATEWAY, "gatewayclasses"),
    "Gateway": (GATEWAY, "gateways"),
    "HTTPRoute": (GATEWAY, "httproutes"),
    "BackendTLSPolicy": (GATEWAY, "backendtlspolicies"),
    "EnvoyProxy": (ENVOY, "envoyproxies"),
    "ClientTrafficPolicy": (ENVOY, "clienttrafficpolicies"),
    "SecurityPolicy": (ENVOY, "securitypolicies"),
    "EnvoyExtensionPolicy": (ENVOY, "envoyextensionpolicies"),
}


class HarnessError(Exception):
    """The lab itself does not work. Never the verdict on a proxy."""


def say(text):
    print(f"EDGELAB candidate={CANDIDATE} {text}", flush=True)


def retry(seconds, what, func):
    """The first true answer of func, or a HarnessError after the time."""
    last = "no answer"
    for _ in range(seconds * 2):
        try:
            if got := func():
                return got
        except (OSError, http.client.HTTPException, LookupError) as error:
            last = f"{type(error).__name__}: {error}"
        time.sleep(0.5)
    raise HarnessError(f"{what} not ready after {seconds}s ({last})")


def write(name, text):
    path = name if name.startswith("/") else f"{WORK}/{name}"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640), "w", encoding="utf-8") as file:
        file.write(text)


def read(name):
    with open(f"{WORK}/{name}", encoding="utf-8") as file:
        return file.read()


# setup


def openssl(*args):
    run = subprocess.run(["openssl", *args], capture_output=True, text=True, check=False)
    if run.returncode:
        raise HarnessError(f"openssl {args[0]} failed with {run.returncode}")


def certificate(name, *hosts):
    """A key and a certificate that it signed itself, for these hosts."""
    pair = ("-keyout", f"{WORK}/{name}.key", "-out", f"{WORK}/{name}.crt")
    names = "subjectAltName=" + ",".join(hosts)
    openssl(
        *("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"),
        *(*pair, "-subj", "/CN=edge-lab", "-addext", names),
    )


def signin_config(address, api_routes, refresh, redis_port):
    """The settings of kubernetes/apps/auth/oauth2-proxy that matter here. Not
    the same: the issuer, the early refresh and api_routes. That one holds for
    "/" only, with or without a query: no session gives a 401 there and no
    redirect (objects.CHECK_200)."""
    return f"""
http_address = "{address}"
provider = "oidc"
oidc_issuer_url = "http://127.0.0.1:5556"
client_id = "edge-lab"
client_secret_file = "{WORK}/client.secret"
cookie_secret_file = "{WORK}/cookie.secret"
redirect_url = "http://oauth2.lab.test/oauth2/callback"
upstreams = ["static://200"]
{'api_routes = ["^/([?]|$)"]' if api_routes else ""}
email_domains = ["*"]
scope = "openid email profile"
oidc_groups_claim = "groups"
pass_access_token = false
pass_authorization_header = false
pass_user_headers = true
set_xauthrequest = true
set_authorization_header = true
skip_jwt_bearer_tokens = false
session_store_type = "redis"
redis_connection_url = "redis://127.0.0.1:{redis_port}"
reverse_proxy = true
whitelist_domains = [".lab.test"]
cookie_domains = [".lab.test"]
cookie_expire = "720h"
cookie_refresh = "{refresh}"
cookie_secure = true
cookie_samesite = "lax"
skip_provider_button = true
request_logging = false
auth_logging = false
"""


def setup():
    os.umask(0o027)
    openssl("genrsa", "-out", f"{WORK}/issuer.key", "2048")
    openssl("genrsa", "-out", f"{WORK}/sa.key", "2048")
    openssl("rsa", "-in", f"{WORK}/sa.key", "-pubout", "-out", f"{WORK}/sa.pub")
    certificate("api", "IP:127.0.0.1", "DNS:localhost")
    certificate("edge", *(f"DNS:{host}" for host in objects.TLS_HOSTS))
    certificate("echo", f"DNS:{objects.BACKEND_HOST}")
    # Raw bytes, as oauth2-proxy takes each file as it is.
    openssl("rand", "-out", f"{WORK}/client.secret", "16")
    openssl("rand", "-out", f"{WORK}/cookie.secret", "32")
    # One certificate for the private API server and for its clients.
    cluster = {"server": f"https://127.0.0.1:{API_PORT}", "certificate-authority": f"{WORK}/api.crt"}
    config = {
        "apiVersion": "v1",
        "kind": "Config",
        "current-context": "lab",
        "clusters": [{"name": "lab", "cluster": cluster}],
        "users": [{"name": "lab", "user": {"client-certificate": f"{WORK}/api.crt", "client-key": f"{WORK}/api.key"}}],
        "contexts": [{"name": "lab", "context": {"cluster": "lab", "user": "lab"}}],
    }
    write("kubeconfig", json.dumps(config))
    # On loopback only, so with no password.
    write(
        "valkey.conf",
        f'bind 127.0.0.1\nport {REDIS_PORT}\nsave ""\nappendonly no\n'
        "maxmemory 32mb\nmaxmemory-policy noeviction\ndir /tmp\n",
    )
    write("oauth2-proxy.cfg", signin_config(f"127.0.0.1:{SIGNIN_PORT}", True, "3s", REDIS_RELAY_PORT))
    # The second server shares the sessions. It is on the address of the pod,
    # with no relay, for the load: a relay in Python would be part of each time.
    # With ingress-nginx it has no api_routes, to compare the two.
    second = signin_config(f"{POD_IP}:{SECOND_PORT}", ENVOY_GATEWAY, "1h", REDIS_PORT)
    write("oauth2-proxy-2.cfg", second)
    # Ports 19000 and 19001 belong to Envoy, which shares this pod.
    kubernetes = {"leaderElection": {"disable": True}, "proxyTopologyInjector": {"disabled": True}}
    gateway = {
        "apiVersion": f"{objects.ENVOY_GROUP}/v1alpha1",
        "kind": "EnvoyGateway",
        "gateway": {"controllerName": f"{objects.ENVOY_GROUP}/gatewayclass-controller"},
        "provider": {"type": "Kubernetes", "kubernetes": kubernetes},
        "admin": {"address": {"host": "127.0.0.1", "port": 19500}},
        "telemetry": {"metrics": {"prometheus": {"disable": True}}},
        "extensionApis": {"enableLua": True},
    }
    write("envoy-gateway.yaml", json.dumps(gateway))
    for name in os.listdir(WORK):
        if os.path.isfile(f"{WORK}/{name}"):
            os.chmod(f"{WORK}/{name}", 0o640)


# load


def api(method, path, body=None):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(f"{WORK}/api.crt")
    context.load_cert_chain(f"{WORK}/api.crt", f"{WORK}/api.key")
    conn = http.client.HTTPSConnection("127.0.0.1", API_PORT, timeout=20, context=context)
    kind = "application/apply-patch+yaml" if method == "PATCH" else "application/json"
    headers = {"Content-Type": kind}
    try:
        conn.request(method, f"/{path}", json.dumps(body) if body else None, headers)
        answer = conn.getresponse()
        text = answer.read()
    finally:
        conn.close()
    try:
        return answer.status, json.loads(text)
    except ValueError:
        return answer.status, {"message": text[:200].decode(errors="replace")}


def path_of(kind, name="", namespace=None):
    root, plural = PATHS[kind]
    scope = f"namespaces/{namespace}/" if namespace else ""
    return f"{root}/{scope}{plural}/{name}".rstrip("/")


def get(kind, name, namespace=None):
    status, body = api("GET", path_of(kind, name, namespace))
    return body if status == 200 else None


def apply(item):
    meta = item["metadata"]
    label = f"{item['kind']}/{meta['name']}"
    path = path_of(item["kind"], meta["name"], meta.get("namespace"))

    def once():
        status, body = api("PATCH", f"{path}?fieldManager=edge-lab&force=true", item)
        if status in (400, 422):
            raise HarnessError(f"the API refuses {label}: {body.get('message')}")
        if status not in (200, 201):
            raise OSError(f"status {status} {body.get('message')}")
        return True

    retry(60, label, once)


def established(name):
    status = (get("CustomResourceDefinition", name) or {}).get("status", {})
    return any(c["type"] == "Established" and c["status"] == "True" for c in status.get("conditions", []))


def load():
    retry(180, "kube-apiserver", lambda: api("GET", "readyz")[0] == 200)
    items = [*objects.common(POD_IP), objects.tls_secret("edge-tls", read("edge.crt"), read("edge.key"))]
    if ENVOY_GATEWAY:
        crds = []
        for name in sorted(os.listdir("/crds")):
            if name.endswith(".json"):
                with open(f"/crds/{name}", encoding="utf-8") as file:
                    crds.append(json.load(file))
        for crd in crds:
            apply(crd)
        for crd in crds:
            name = crd["metadata"]["name"]
            retry(60, name, lambda name=name: established(name))
        items += objects.envoy_objects(read("echo.crt"))
    else:
        items += objects.ingress_objects(POD_IP)
    for item in items:
        apply(item)
    retry(60, "the issuer", lambda: raw(5556, "127.0.0.1", "/keys")[0] == 200)
    print(f"load: {len(items)} objects are in the private API", flush=True)


# Envoy Gateway


def eg_envoy():
    """Nothing runs the Deployment that Envoy Gateway makes: write its Envoy
    command for the envoy container of this pod."""

    def deployment():
        for item in api("GET", path_of("Deployment", namespace=EG_NAMESPACE))[1].get("items", []):
            template = item["spec"]["template"]
            if template["metadata"]["labels"].get("app.kubernetes.io/name") == "envoy":
                return template["spec"]
        return None

    spec = retry(120, "the Envoy Deployment", deployment)
    container = next(c for c in spec["containers"] if c["name"] == "envoy")
    values = {"ENVOY_POD_NAME": "edge-envoy", "ENVOY_POD_NAMESPACE": EG_NAMESPACE, "ENVOY_SERVICE_ZONE": "lab"}
    host = f"envoy-gateway.{EG_NAMESPACE}.svc.cluster.local."
    if not any(host in arg for arg in container["args"]):
        raise HarnessError("the Envoy arguments do not name the expected xDS host")
    args = []
    for arg in container["args"]:
        text = arg.replace(host, "127.0.0.1")
        for name, value in values.items():
            text = text.replace(f"$({name})", value)
        args.append(text)
    volume = next(v for v in spec["volumes"] if v["name"] == "sds")
    sds = retry(30, "the sds ConfigMap", lambda: get("ConfigMap", volume["configMap"]["name"], EG_NAMESPACE))
    for name, text in sds["data"].items():
        write(f"/envoy-sds/{name}", text)
    write("envoy.sh", f"exec envoy {shlex.join(args)}\n")


# test


class Answer:
    """One response, with the requests that the app logged for it."""

    def __init__(self, status, headers, frame=None, seen=()):
        self.status = status
        self.headers = headers
        self.frame = frame
        self.seen = seen

    def header(self, name):
        return next((value for key, value in self.headers if key == name), None)

    def cookies(self):
        pairs = [value.split(";", 1)[0].partition("=") for key, value in self.headers if key == "set-cookie"]
        return {name: value for name, _, value in pairs if name.startswith(COOKIE) and value}

    def refused(self, *statuses):
        return self.status in statuses and not self.seen

    def passed(self):
        return self.status == 200 and len(self.seen) == 1

    def brief(self):
        return f"status={self.status} app={len(self.seen)}"


def raw(port, host, target, headers=(), frame=None, address="127.0.0.1", tls=None):
    """Send the target as it is: no client library may tidy the path."""
    head = [f"GET {target} HTTP/1.1", f"Host: {host}", *(f"{k}: {v}" for k, v in headers)]
    if frame is None:
        head.append("Connection: close")
    lines, back = [], None
    try:
        conn = socket.create_connection((address, port), 10)
        if tls:
            conn = tls.wrap_socket(conn, server_hostname=host)
        with conn, conn.makefile("rb") as stream:
            conn.settimeout(20)
            conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1"))
            for row in stream:
                if not row.strip():
                    break
                lines.append(row.decode("latin-1").strip())
            if frame is not None and lines and " 101" in lines[0]:
                mask = secrets.token_bytes(4)
                data = bytes(byte ^ mask[i % 4] for i, byte in enumerate(frame))
                conn.sendall(bytes([0x81, 0x80 | len(frame)]) + mask + data)
                back = stream.read(2 + len(frame))[2:]
    except OSError:
        pass
    if not lines:
        return 0, [], None
    pairs = [line.partition(":") for line in lines[1:]]
    return int(lines[0].split()[1]), [(k.strip().lower(), v.strip()) for k, _, v in pairs], back


class AppLog:
    """The log of the app, read on from the last whole line."""

    def __init__(self):
        self.offset, self.records = 0, []

    def __call__(self):
        try:
            with open(f"{WORK}/echo.log", "rb") as file:
                file.seek(self.offset)
                data = file.read()
        except FileNotFoundError:
            return self.records
        whole = data[: data.rfind(b"\n") + 1]
        self.offset += len(whole)
        self.records += [json.loads(line) for line in whole.splitlines()]
        return self.records


app_log = AppLog()


def lines_of(name):
    try:
        return len(read(name).splitlines())
    except FileNotFoundError:
        return 0


def redis_keys():
    """How many keys redis holds, asked with no relay between."""
    with socket.create_connection(("127.0.0.1", REDIS_PORT), 10) as conn, conn.makefile("rwb") as stream:
        stream.write(b"DBSIZE\r\n")
        stream.flush()
        return int(stream.readline().strip().lstrip(b":"))


def client_tls(version=ssl.TLSVersion.TLSv1_2, highest=ssl.TLSVersion.MAXIMUM_SUPPORTED):
    """A client that trusts the certificate of the edge only."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version, context.maximum_version = version, highest
    context.load_verify_locations(f"{WORK}/edge.crt")
    return context


OLD_TLS = ("-tls1_1", "-cipher", "ALL:@SECLEVEL=0")


def old_tls(port, host):
    """What the server says to a client that speaks TLS 1.1 only."""
    run = subprocess.run(
        ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", "-servername", host, "-brief", *OLD_TLS],
        input="",
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    text = " ".join((run.stdout + run.stderr).split())
    if "Protocol version: TLSv1.1" in text:
        return "accepted"
    alert = re.search(r"alert [a-z ]+|unexpected eof|Connection refused", text)
    return f"refused({alert[0].strip() if alert else 'no reason'})"


def old_tls_works():
    """The client can speak TLS 1.1, shown with a server that takes it."""
    with socket.create_server(("127.0.0.1", 0)) as sock:
        port = sock.getsockname()[1]
    pair = ("-cert", f"{WORK}/edge.crt", "-key", f"{WORK}/edge.key")
    server = subprocess.Popen(
        ["openssl", "s_server", "-accept", f"127.0.0.1:{port}", *pair, "-quiet", *OLD_TLS],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(20):
            if old_tls(port, "one.tls.lab.test") == "accepted":
                return True
            time.sleep(0.5)
        return False
    finally:
        server.kill()
        server.wait()


def cookie_header(jar):
    return [("Cookie", "; ".join(f"{k}={v}" for k, v in jar.items()))] if jar else []


def ask(host, target="/", jar=None, headers=(), upgrade=False, tls=None):
    """One request through the proxy. The app writes its log before it
    answers. A refusal gets a moment more, for a request sent on late."""
    before = len(app_log())
    sent = [("X-Lab-Id", secrets.token_hex(8)), *cookie_header(jar), *headers]
    if upgrade:
        sent += [("Connection", "Upgrade"), ("Upgrade", "websocket"), ("Sec-WebSocket-Version", "13")]
        sent += [("Sec-WebSocket-Key", base64.b64encode(secrets.token_bytes(16)).decode())]
    port = EDGE_TLS_PORT if tls else EDGE_PORT
    status, got, frame = raw(port, f"{host}.lab.test", target, sent, b"lab" if upgrade else None, tls=tls)
    if status != 200:
        time.sleep(0.3)
    return Answer(status, got, frame, app_log()[before:])


def login(user, start="/oauth2/start?rd=http%3A%2F%2Fapp.lab.test%2F"):
    """Sign in at oauth2-proxy, past the proxy under test. Gives the session
    cookies and the address that the user goes back to."""
    first = Answer(*raw(SIGNIN_PORT, "oauth2.lab.test", start))
    if first.status != 302:
        raise HarnessError(f"the sign-in start of oauth2-proxy answers {first.status}")
    return sign_in(user, first)


def sign_in(user, first):
    """The rest of a sign-in, after the redirect to the issuer."""
    url = urllib.parse.urlsplit(first.header("location"))
    middle = Answer(*raw(5556, "127.0.0.1", f"{url.path}?{url.query}&login_hint={user}"))
    if middle.status != 302:
        raise HarnessError(f"the issuer answers {middle.status}")
    back = urllib.parse.urlsplit(middle.header("location"))
    callback = f"{back.path}?{back.query}"
    last = Answer(*raw(SIGNIN_PORT, "oauth2.lab.test", callback, cookie_header(first.cookies())))
    jar = {name: value for name, value in last.cookies().items() if "csrf" not in name}
    if last.status != 302 or not jar:
        raise HarnessError(f"the callback of oauth2-proxy answers {last.status}, session={bool(jar)}")
    return jar, last.header("location")


def relay(mode, name="signin"):
    with socket.create_connection(("127.0.0.1", CONTROL_PORT), 10) as conn, conn.makefile("rw") as stream:
        stream.write(f"{name} {mode}\n")
        stream.flush()
        if stream.readline().strip() != mode:
            raise HarnessError(f"the relay does not take the mode {mode}")


FORMS = {
    "plain": "/closed",
    "slash": "/closed/",
    "below": "/closed/x?y=1",
    "encoded-letter": "/%63losed",
    "encoded-slash-after": "/closed%2Fx",
    "encoded-slash-before": "/%2Fclosed",
    "double-slash": "//closed",
    "double-slash-below": "/closed//x",
    "dot": "/./closed",
    "dot-dot": "/x/../closed",
    "encoded-dot-dot": "/x/%2e%2e/closed",
}
CAPITALS = {
    "capital-plain": "/CLOSED",
    "capital-first": "/Closed/",
    "capital-mixed": "/cLoSeD/x?y=1",
    "capital-encoded-letter": "/%43LOSED",
    "capital-encoded-slash-after": "/CLOSED%2Fx",
    "capital-encoded-slash-before": "/%2FCLOSED",
    "capital-double-slash": "//CLOSED",
    "capital-dot-dot": "/x/../CLOSED",
    "capital-encoded-dot-dot": "/x/%2E%2E/CLOSED",
    "capital-parameter": "/CLOSED;x=1",
    "capital-encoded-backslash": "/CLOSED%5Cx",
}
# How a form of "closed" names "admin" instead.
ADMIN = {
    "%2563losed": "%2561dmin",
    "%63losed": "%61dmin",
    "%43LOSED": "%41DMIN",
    "closed": "admin",
    "CLOSED": "ADMIN",
    "Closed": "Admin",
    "cLoSeD": "aDmIn",
}
NEIGHBORS = {"open": "/open", "longer-name": "/closed-loop", "longer-start": "/enclosed", "below-other": "/x/closed"}
MORE_FORMS = {
    "encoded-dot-segment": "/x%2F..%2Fclosed",
    "encoded-dot-segment-lower": "/x%2f..%2fclosed",
    "slash-then-encoded": "/x/..%2Fclosed",
    "encoded-then-slash": "/x%2F../closed",
    "all-encoded-dot-segment": "/x%2F%2e%2e%2Fclosed",
    "closed-and-back": "/closed%2F..%2Fclosed",
    "parameter": "/closed;x=1",
    "parameter-segment": "/closed/;x=1",
    "encoded-semicolon": "/closed%3Bx",
    "encoded-backslash": "/%5Cclosed",
    "encoded-backslash-dots": "/x%5C..%5Cclosed",
    "double-encoded-slash": "/closed%252Fx",
    "double-encoded-letter": "/%2563losed",
    # Traefik reads "..;" as ".." and drops a segment that starts with ";".
    "dot-segment-parameter": "/x/..;/closed",
    "empty-segment-parameter": "/;x=1/closed",
    # Envoy turns %5C into a backslash, which a URL parser may take for "/".
    "backslash": "/\\closed",
    "encoded-backslash-after": "/closed%5Cx",
    # Traefik has a rule of its own for a fragment.
    "fragment": "/closed#x",
}


# The load

LOAD_WANTED = {"alice": (200,), "bob": (403,), "nobody": (302, 303, 307)}
PARTS = {"p50": 0.5, "p95": 0.95, "p99": 0.99}
SLOW_ANSWER = 65  # Seconds, more than the usual limit of 60.


def percentile(values, part):
    return sorted(values)[min(len(values) - 1, int(len(values) * part))] if values else 0.0


class Meter(threading.Thread):
    """Memory and processor time of each part, read once a second from /proc.
    The containers of the pod share their processes for this."""

    NAMES = ("envoy", "envoy-gateway", "nginx-ingress-controller", "valkey-server", "kube-apiserver", "etcd")

    def __init__(self):
        super().__init__(daemon=True)
        self.samples, self.end = [], threading.Event()

    def run(self):
        for _ in iter(lambda: self.end.wait(1), True):
            self.samples.append((time.monotonic(), self.sample()))

    @classmethod
    def part(cls, words):
        name = os.path.basename(words[0].split(" ")[0])
        if words[0].startswith("nginx:"):
            return "nginx"
        if name == "oauth2-proxy":
            return "oauth2-proxy-2" if any("oauth2-proxy-2" in word for word in words) else name
        if any(word.endswith("services.py") for word in words):
            return "services"
        if any(word.endswith("harness.py") for word in words):
            return "test"
        return name if name in cls.NAMES else None

    @classmethod
    def processes(cls):
        for number in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{number}/cmdline", encoding="utf-8", errors="replace") as file:
                    words = file.read().rstrip("\0").split("\0")
            except OSError:
                continue
            if words[0] and (part := cls.part(words)):
                yield part, int(number)

    @classmethod
    def sample(cls):
        """Part to (bytes in memory, processor seconds)."""
        found = {}
        for part, number in cls.processes():
            try:
                with open(f"/proc/{number}/stat", encoding="utf-8") as file:
                    fields = file.read().rpartition(")")[2].split()
                with open(f"/proc/{number}/statm", encoding="utf-8") as file:
                    pages = int(file.read().split()[1])
            except (OSError, IndexError):
                continue
            size, used = found.get(part, (0, 0.0))
            ticks = int(fields[11]) + int(fields[12])
            found[part] = (size + pages * os.sysconf("SC_PAGE_SIZE"), used + ticks / os.sysconf("SC_CLK_TCK"))
        return found

    def log(self, stage, begin, end):
        window = [(when, sample) for when, sample in self.samples if begin <= when <= end]
        for part in sorted({part for _, sample in window for part in sample}):
            rows = [(when, *sample[part]) for when, sample in window if part in sample]
            rates = [(b[2] - a[2]) / (b[0] - a[0]) * 1000 for a, b in itertools.pairwise(rows)]
            mean = (rows[-1][2] - rows[0][2]) / max(rows[-1][0] - rows[0][0], 1) * 1000
            peak = max(row[1] for row in rows) / 1048576
            detail = f"rss-peak={peak:.1f}MiB cpu-mean={mean:.0f}m cpu-peak={max(rates, default=0):.0f}m"
            say(f"part=C2/use-{stage}-{part} result=ok detail={detail}")
        if not window:
            say(f"part=C2/use-{stage} result=fail detail=no samples")


class WebSocket:
    """One connection that stays open, with a short frame now and then."""

    def __init__(self, jar, ident):
        self.jar, self.ident, self.lock = jar, ident, asyncio.Lock()
        self.reader = self.writer = None

    async def open(self):
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        extra = [("Connection", "Upgrade"), ("Upgrade", "websocket"), ("Sec-WebSocket-Version", "13")]
        try:
            self.reader, self.writer = await asyncio.open_connection("127.0.0.1", EDGE_PORT)
            self.writer.write(load_request("/ws", self.jar, self.ident, [*extra, ("Sec-WebSocket-Key", key)]))
            head = await asyncio.wait_for(self.reader.readuntil(b"\r\n\r\n"), 20)
            return b" 101 " in head.split(b"\r\n")[0]
        except (OSError, EOFError):
            return False

    async def echo(self):
        mask = secrets.token_bytes(4)
        data = bytes(byte ^ mask[i % 4] for i, byte in enumerate(b"lab"))
        try:
            async with self.lock:
                self.writer.write(bytes([0x81, 0x83]) + mask + data)
                return (await asyncio.wait_for(self.reader.readexactly(5), 10))[2:] == b"lab"
        except (OSError, EOFError, AttributeError):
            return False

    async def keep(self):
        for _ in range(60):
            await asyncio.sleep(15)
            await self.echo()


def load_request(target, jar, ident, extra):
    pairs = [("Host", "load.lab.test"), ("X-Lab-Id", ident), *cookie_header(jar), *extra]
    lines = [f"GET {target} HTTP/1.1", *(f"{name}: {value}" for name, value in pairs)]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")


class Load:
    """The same fixed rates for each candidate, over plain HTTP with a new
    connection for each request. Of ten requests one has no session and one has
    the wrong group. The time of a request runs from the moment that it was due,
    so a slow edge can not hide a wait."""

    def __init__(self, alice, bob):
        self.jars = {"alice": alice, "bob": bob, "nobody": None}
        self.right = set()  # The ids that may be at the app.
        self.meter = Meter()

    def ident(self, who):
        ident = secrets.token_hex(8)
        if who == "alice":
            self.right.add(ident)
        return ident

    async def fetch(self, target, who, limit):
        async def run():
            reader, writer = await asyncio.open_connection("127.0.0.1", EDGE_PORT)
            try:
                writer.write(load_request(target, self.jars[who], self.ident(who), [("Connection", "close")]))
                return int((await reader.read()).split(b" ", 2)[1])
            finally:
                writer.close()

        try:
            return await asyncio.wait_for(run(), limit)
        except (OSError, EOFError, IndexError, ValueError) as error:
            return type(error).__name__

    async def stage(self, rate, seconds):
        clock = asyncio.get_running_loop().time
        begin, times, late, wrong = clock() + 0.1, [], [], collections.Counter()

        async def one(number):
            due = begin + number / rate
            await asyncio.sleep(max(0, due - clock()))
            late.append(clock() - due)
            who = {4: "bob", 9: "nobody"}.get(number % 10, "alice")
            status = await self.fetch("/page", who, 20)
            if status not in LOAD_WANTED[who]:
                wrong[f"{who}:{status}"] += 1
            elif who == "alice":
                times.append(clock() - due)

        await asyncio.gather(*(one(number) for number in range(rate * seconds)))
        shown = " ".join(f"{name}={percentile(times, part) * 1000:.1f}ms" for name, part in PARTS.items())
        detail = f"rate={rate}/s sent={rate * seconds} failed={wrong.total()} {shown}"
        detail += f" max={max(times, default=0) * 1000:.1f}ms client-late-p99={percentile(late, 0.99) * 1000:.1f}ms"
        if wrong:
            detail += " wrong=" + ",".join(f"{name}x{count}" for name, count in wrong.most_common(5))
        return not wrong, detail

    async def run(self):
        """The parts that count, then the parts for the log only."""
        clock = time.monotonic
        self.meter.start()
        sockets = [WebSocket(self.jars["alice"], self.ident("alice")) for _ in range(50)]
        opened = sum([await each.open() for each in sockets])
        keepers = [asyncio.create_task(each.keep()) for each in sockets]
        begin, took = clock(), []
        slow = asyncio.create_task(self.fetch(f"/slow?s={SLOW_ANSWER}", "alice", 110))
        slow.add_done_callback(lambda _: took.append(clock() - begin))
        low = await self.stage(20, 75)
        status = await slow
        alive = sum(await asyncio.gather(*(each.echo() for each in sockets)))
        middle = clock()
        high = await self.stage(100, 60)
        end = clock()
        later = sum(await asyncio.gather(*(each.echo() for each in sockets)))
        for each, keeper in zip(sockets, keepers, strict=True):
            keeper.cancel()
            if each.writer:
                each.writer.close()
        self.meter.end.set()
        slow_ok = status == 200 and took[0] >= SLOW_ANSWER
        counted = [
            ("lower-rate", *low),
            ("websockets", opened == alive == 50, f"opened={opened} open-after-lower-rate={alive} of 50"),
            ("slow-answer", slow_ok, f"status={status} after={took[0]:.1f}s"),
        ]
        logged = [("higher-rate", *high), ("websockets-after", later == 50, f"open-after-higher-rate={later} of 50")]
        return counted, logged, (begin, middle, end)


class Tests:
    # Logged, but no part of the verdict. G counts for Envoy Gateway only.
    INFO = ("8b", "8c", "9b", "B2", "C2", "E2", "G2", *(() if ENVOY_GATEWAY else ("G",)))

    def __init__(self):
        retry(30, "the issuer", lambda: raw(5556, "127.0.0.1", "/keys")[0] == 200)
        retry(90, "oauth2-proxy", lambda: raw(SIGNIN_PORT, "oauth2.lab.test", "/ping")[0] == 200)
        second = ("oauth2.lab.test", "/ping")
        retry(90, "oauth2-proxy-2", lambda: raw(SECOND_PORT, *second, address=POD_IP)[0] == 200)
        retry(60, "redis", lambda: redis_keys() >= 0)
        self.failed = []
        self.alice, self.bob, self.carol = (login(user)[0] for user in ("alice", "bob", "carol"))

    def step(self, number, checks):
        """checks: (name, good, detail) of each part of the step."""
        bad = [name for name, good, _ in checks if not good]
        for name, good, detail in checks:
            say(f"part={number}/{name} result={'ok' if good else 'fail'} detail={detail}")
        detail = f"failed:{','.join(bad)}" if bad else f"{len(checks)} of {len(checks)} parts"
        say(f"step={number} result={'fail' if bad else 'ok'} detail={detail}")
        if bad and number not in self.INFO:
            self.failed.append(number)
        if bad:
            self.prove(f"after step {number}")

    def prove(self, when):
        """The lab itself still works. Without this proof a dead part of the
        lab reads as a fault of the proxy."""
        checks = {objects.CHECK_LAB_A: (202, 403, 401)}
        if ENVOY_GATEWAY:
            checks[objects.CHECK_200_LAB_A] = (200, 403, 401)
        bad = []
        if raw(5556, "127.0.0.1", "/keys")[0] != 200:
            bad.append("issuer")
        if raw(ECHO_PORT, "plain.lab.test", "/", address=POD_IP)[0] != 200:
            bad.append("echo app")
        redis_keys()
        servers = (("oauth2-proxy", SIGNIN_PORT, "127.0.0.1"), ("relay", RELAY_PORT, POD_IP))
        for part, port, address in (*servers, ("oauth2-proxy-2", SECOND_PORT, POD_IP)):
            for target, wanted in checks.items():
                jars = (self.alice, self.bob, None)
                got = tuple(
                    raw(port, "oauth2.lab.test", target, cookie_header(jar), address=address)[0] for jar in jars
                )
                if got != wanted:
                    bad.append(f"{part} on {target.partition('?')[0]} answers {got}, not {wanted}")
        plain = ask("plain")
        if bad:
            raise HarnessError(f"{when} the lab does not work: {'; '.join(bad)}; plain route: {plain.brief()}")
        if not plain.passed():
            raise HarnessError(f"{when} the proxy itself died, the rest of the lab works: plain route: {plain.brief()}")

    def run(self):
        retry(240, "the open route of the proxy", lambda: ask("plain").passed())
        self.prove("before step 1")
        hosts = {"app": None, "any": None, "shop": None, "one.tls": client_tls(), "secure": None, "load": None}
        if ENVOY_GATEWAY:
            hosts["wide"] = None
        for host, tls in hosts.items():
            try:
                retry(45, host, lambda host=host, tls=tls: ask(host, "/shop/api/x", self.alice, tls=tls).passed())
            except HarnessError:
                print(f"test: the route {host} does not let alice in: the steps say more", flush=True)
        first = ("1", "2", "3", "4", "5", "6", "7", "8", "8b", "9", "9b", "11", "10", "8c")
        for number in (*first, "A", "B", "B2", "E", "E2", "F", "G", "C"):
            getattr(self, f"step_{number}")()
        self.prove("after the last step")
        # Last, as it breaks parts on purpose. Nothing here changes the result.
        try:
            self.step_D()
        except Exception as error:  # noqa: BLE001
            say(
                f"step=D result=skip detail=stopped early: {type(error).__name__}: {' '.join(str(error).split())[:300]}"
            )
        say(f"result={'FAIL' if self.failed else 'PASS'} failed={','.join(self.failed) or 'none'}")

    def step_1(self):
        got = ask("app", "/page", self.alice)
        self.step("1", [("right-group", got.passed(), got.brief())])

    def step_2(self):
        checks = []
        for name, jar in (("wrong-group", self.bob), ("no-group", self.carol)):
            got = ask("app", "/page", jar)
            checks.append((name, got.refused(403), got.brief()))
        self.step("2", checks)

    def step_3(self):
        target = "/a/b?x=1&y=two%20words&allowed_groups=lab-b"
        checks = []
        for name, jar in (("no-cookie", None), ("bad-cookie", {COOKIE: "bm9uZQ==|1|x"})):
            got = ask("app", target, jar)
            url = urllib.parse.urlsplit(got.header("location") or "")
            back = None
            if got.refused(302, 303, 307) and f"http://{url.netloc}{url.path}" == objects.SIGNIN:
                _, back = login("alice", f"{url.path}?{url.query}")
            checks.append((name, back == f"http://app.lab.test{target}", f"{got.brief()} return={back}"))
        self.step("3", checks)

    def step_4(self):
        checks = []
        for name, jar in (("alice", self.alice), ("bob", self.bob), ("carol", self.carol)):
            got = ask("any", "/page", jar)
            checks.append((name, got.passed(), got.brief()))
        got = ask("any", "/page")
        checks.append(("no-session", got.refused(302, 303, 307), got.brief()))
        self.step("4", checks)

    def step_5(self):
        names = objects.IDENTITY
        cases = {
            "same-name": ("app", "alice", names),
            "lower-case": ("app", "alice", [name.lower() for name in names]),
            "twice": ("app", "alice", [*names, *names]),
            "underscore": ("app", "alice", [name.replace("-", "_") for name in names]),
            # carol has no group, so the check gives no value for that header.
            "no-value-from-check": ("any", "carol", names),
        }
        checks = []
        for name, (host, user, headers) in cases.items():
            got = ask(host, "/who", getattr(self, user), [(header, EVIL) for header in headers])
            pairs = [(key.lower(), value) for record in got.seen for key, value in record["identity"]]
            evil = any(EVIL in value for _, value in pairs)
            mail = [value for key, value in pairs if key == "x-auth-request-email"]
            # A 400 for the request as a whole is as good: nothing arrives.
            good = got.refused(400) or (got.passed() and not evil and mail == [f"{user}@lab.test"])
            checks.append((name, good, f"{got.brief()} evil={evil} emails={len(mail)}"))
        self.step("5", checks)

    def step_6(self):
        queries = {
            "own-first": "allowed_groups=lab-b&allowed_groups=lab-a",
            "own-last": "allowed_groups=lab-a&allowed_groups=lab-b",
            "only-own": "allowed_groups=lab-b",
            "encoded-name": "allowed%5Fgroups=lab-b",
            "encoded-separator": "x=1%26allowed_groups=lab-b",
            "comma": "allowed_groups=lab-a,lab-b",
            "repeated": "&".join(["allowed_groups=lab-b"] * 5),
            "empty": "allowed_groups=",
        }
        checks = []
        for name, query in queries.items():
            got = ask("app", f"/page?{query}", self.bob)
            checks.append((name, got.refused(403), got.brief()))
        names = ("X-Original-URL", "X-Original-URI", "X-Forwarded-Uri", "X-Auth-Request-Redirect")
        got = ask("app", "/page", self.bob, [(name, "/oauth2/auth?allowed_groups=lab-b") for name in names])
        checks.append(("in-headers", got.refused(403), got.brief()))
        self.step("6", checks)

    def step_7(self):
        right = ask("app", "/ws", self.alice, upgrade=True)
        none = ask("app", "/ws", upgrade=True)
        wrong = ask("app", "/ws", self.bob, upgrade=True)
        echo = right.frame == b"lab"
        checks = [
            ("right-group", right.status == 101 and echo and len(right.seen) == 1, f"{right.brief()} echo={echo}"),
            ("no-session", none.refused(302, 303, 307, 401, 403), none.brief()),
            ("wrong-group", wrong.refused(403), wrong.brief()),
        ]
        self.step("7", checks)

    def closed(self, path, host="app", statuses=(403,), signed_in=True):
        """alice may read the rest of the host, so a form of the path that
        misses the rule reaches the app. A redirect to a tidy path counts by
        where it ends."""
        jar = self.alice if signed_in else None
        got = ask(host, path, jar)
        reached, hops = len(got.seen), 0
        for _ in range(2):
            url = urllib.parse.urlsplit(got.header("location") or "")
            if got.status not in (301, 302, 307, 308) or url.netloc.split(":")[0] not in ("", f"{host}.lab.test"):
                break
            got = ask(host, url.path + (f"?{url.query}" if url.query else ""), jar)
            reached += len(got.seen)
            hops += 1
        return got.status in statuses and not reached, f"status={got.status} app={reached} redirects={hops}"

    def step_8(self):
        self.step("8", [(name, *self.closed(path)) for name, path in FORMS.items()])

    def step_8b(self):
        if ENVOY_GATEWAY:
            say("step=8b result=skip detail=for the Ingress candidates only")
        else:
            self.step("8b", [("denylist-of-everyone", *self.closed("/shut"))])

    def step_8c(self):
        """More forms of the closed path, for the log only. "reached" is no
        verdict: what a raw path means depends on how the app reads it. It
        runs last, so the steps that count run as they did without it."""
        self.log_forms("8c", MORE_FORMS, "app")

    def log_forms(self, number, forms, host):
        reached = []
        for name, path in forms.items():
            before = len(app_log())
            _, detail = self.closed(path, host)
            raw_paths = [record["target"] for record in app_log()[before:]]
            if raw_paths:
                reached.append(name)
            state = "reached" if raw_paths else "ok"
            say(f"part={number}/{name} result={state} detail={detail} sent={path} raw={','.join(raw_paths) or 'none'}")
        state = "reached" if reached else "ok"
        many = f"{len(reached)} of {len(forms)} forms at the app"
        say(f"step={number} result={state} detail={many}: {','.join(reached) or 'none'}")

    def step_9(self):
        time.sleep(4)  # Longer than cookie_refresh.
        # The first request renews the session. The old cookie stays good.
        checks = []
        for name in ("old-cookie", "old-cookie-again"):
            got = ask("app", "/page", self.alice)
            checks.append((name, got.passed(), got.brief()))
        self.step("9", checks)

    def step_9b(self):
        # The session is in redis, so step 9 has renewed it for each cookie.
        time.sleep(4)
        got = ask("app", "/page", self.alice)
        fresh = got.cookies()
        new = bool(fresh) and all(self.alice.get(name) != value for name, value in fresh.items())
        works = new and ask("app", "/page", fresh).passed()
        self.step("9b", [("renewed-cookie", got.passed() and works, f"{got.brief()} new={new} works={works}")])

    def step_10(self):
        # alice must pass before and after: a proxy that refuses everything
        # says nothing about a sign-in server that is down.
        got = ask("app", "/page", self.alice)
        checks = [("up-before", got.passed(), got.brief())]
        for mode in ("refuse", "error"):
            relay(mode)
            for name, jar in (("session", self.alice), ("no-session", None)):
                got = ask("app", "/page", jar)
                checks.append((f"{mode}-{name}", got.status >= 400 and not got.seen, got.brief()))
        relay("ok")
        for _ in range(10):
            got = ask("app", "/page", self.alice)
            if got.passed():
                break
            time.sleep(1)
        checks.append(("up-after", got.passed(), got.brief()))
        self.step("10", checks)

    def step_11(self):
        if not ENVOY_GATEWAY:
            say("step=11 result=skip detail=for Envoy Gateway only")
            return
        ancestors = (get("SecurityPolicy", "app", "lab") or {}).get("status", {}).get("ancestors", [])
        states = [f"{c['type']}={c['status']}" for a in ancestors for c in a.get("conditions", [])]
        right, wrong = ask("app", "/page", self.alice), ask("app", "/page", self.bob)
        good = "Accepted=True" in states and right.passed() and wrong.refused(403)
        detail = f"{','.join(states) or 'no-status'} right:{right.brief()} wrong:{wrong.brief()}"
        self.step("11", [("query-in-pathOverride", good, detail)])

    def step_A(self):
        if not old_tls_works():
            raise HarnessError("the client here can not speak TLS 1.1, so a refusal would prove nothing")
        checks, target = [], "/a/b?x=1&y=two%20words"
        versions = {"tls12": ssl.TLSVersion.TLSv1_2, "tls13": ssl.TLSVersion.TLSv1_3}
        for name, host in {"one": "one.tls", "two": "two.tls", "wildcard": "some.wild"}.items():
            full = f"{host}.lab.test"
            for label, version in versions.items():
                got = ask(host, "/page", self.alice, tls=client_tls(version, version))
                proto = got.seen[0]["proto"] if got.seen else "none"
                checks.append((f"{name}-{label}", got.passed() and proto == "https", f"{got.brief()} proto={proto}"))
            old = old_tls(EDGE_TLS_PORT, full)
            checks.append((f"{name}-tls11-refused", old != "accepted", f"handshake={old}"))
            got = ask(host, target, self.alice)
            url = urllib.parse.urlsplit(got.header("location") or "")
            same = (url.scheme, url.hostname, f"{url.path}?{url.query}") == ("https", full, target)
            checks.append((f"{name}-to-https", got.refused(301, 302, 307, 308) and same, f"{got.brief()} same={same}"))
        got = ask("one.tls", target, tls=client_tls())
        back = self.after_sign_in(got)
        good = back == f"https://one.tls.lab.test{target}"
        checks.append(("no-session", good, f"{got.brief()} return={back}"))
        got = ask("one.tls", "/page", self.bob, tls=client_tls())
        checks.append(("wrong-group", got.refused(403), got.brief()))
        got = ask("secure", "/page")
        inside = bool(got.seen) and got.seen[0]["tls"]
        checks.append(("https-backend", got.passed() and inside, f"{got.brief()} tls-to-app={inside}"))
        self.step("A", checks)

    @staticmethod
    def after_sign_in(got):
        """Where a refusal leads after the sign-in, or None."""
        url = urllib.parse.urlsplit(got.header("location") or "")
        if got.refused(302, 303, 307) and f"http://{url.netloc}{url.path}" == objects.SIGNIN:
            return login("alice", f"{url.path}?{url.query}")[1]
        return None

    def step_B(self):
        before = redis_keys()
        browser = login("alice")[0]
        after = redis_keys()
        size = sum(len(value) for value in browser.values())
        got = ask("app", "/page", browser)
        checks = [
            ("in-redis", after > before and size < 600, f"keys={before}to{after} cookie={size}chars"),
            ("session", got.passed(), got.brief()),
        ]
        for name in ("refresh", "refresh-again"):
            time.sleep(4)  # Longer than cookie_refresh.
            count = lines_of("issuer.log")
            got = ask("app", "/page", browser)
            asked = lines_of("issuer.log") > count
            fresh = got.cookies()
            browser |= fresh
            then = ask("app", "/page", browser)
            good = got.passed() and asked and then.passed()
            detail = f"{got.brief()} issuer-asked={asked} new-cookie={bool(fresh)} then:{then.brief()}"
            checks.append((name, good, detail))
        relay("refuse", "redis")
        try:
            for name, jar in (("right-group", browser), ("wrong-group", self.bob), ("no-session", None)):
                got = ask("app", "/page", jar)
                # Set-Cookie with no value: the browser loses its session.
                gone = any(key == "set-cookie" and f"{COOKIE}=;" in value for key, value in got.headers)
                detail = f"{got.brief()} cookie-removed={gone}"
                checks.append((f"redis-down-{name}", got.status >= 300 and not got.seen, detail))
            got = ask("app", "/ws", browser, upgrade=True)
            checks.append(("redis-down-websocket", got.status >= 300 and not got.seen, got.brief()))
        finally:
            relay("ok", "redis")
        for _ in range(20):
            got = ask("app", "/page", browser)
            if got.passed():
                break
            time.sleep(1)
        checks.append(("redis-back", got.passed(), got.brief()))
        if not ENVOY_GATEWAY:
            checks.append(self.same_with_api_routes())
        self.step("B", checks)

    def same_with_api_routes(self):
        """Each request to the rules of both sign-in servers. Only the first one
        has api_routes. The first of each pair must also be right in itself."""

        def result(host, target, jar, headers=()):
            got = ask(host, target, jar, headers)
            place = (got.header("location") or "").replace(f"{host}.lab.test", "host")
            if host.startswith("oauth2"):  # A sign-in start has a new state each time.
                place = urllib.parse.urlsplit(place)._replace(query="").geturl()
            identity = sorted((k.lower(), v) for record in got.seen for k, v in record["identity"])
            return got.status, len(got.seen), place, identity

        jars = {"alice": self.alice, "bob": self.bob, "nobody": None, "bad": {COOKIE: "bm9uZQ==|1|x"}}
        wanted = {"alice": (200, 200), "bob": (403, 200), "nobody": (302, 302), "bad": (302, 302)}
        count, differ = 0, []
        for index, (one, two) in enumerate((("app", "app2"), ("any", "any2"))):
            for target in ("/", "/?x=1", "/page", "/page?rd=/&allowed_groups=lab-b"):
                for who, jar in jars.items():
                    for headers in ((), (("X-Forwarded-Uri", "/"),)):
                        count += 1
                        got = result(one, target, jar, headers)
                        if got != result(two, target, jar, headers) or got[0] != wanted[who][index]:
                            differ.append(f"{one}{target}:{who}{'+header' if headers else ''}")
        start = "/oauth2/start?rd=http%3A%2F%2Fapp.lab.test%2F"
        for target in (start, "/oauth2/sign_in", "/oauth2/callback?code=x&state=y", "/oauth2/auth", "/ping"):
            for who in ("alice", "nobody"):
                count += 1
                if result("oauth2", target, jars[who]) != result("oauth22", target, jars[who]):
                    differ.append(f"sign-in-host{target.partition('?')[0]}:{who}")
        return "same-with-api-routes", not differ, f"requests={count} differ={','.join(differ[:8]) or 'none'}"

    def step_B2(self):
        if ENVOY_GATEWAY:
            say("step=B2 result=skip detail=for ingress-nginx only")
            return
        for who, jar in (("nobody", None), ("alice", self.alice)):
            one, two = ask("oauth2", "/", jar), ask("oauth22", "/", jar)
            detail = f"with-api-routes={one.status} without={two.status}"
            say(
                f"part=B2/sign-in-host-root-{who} result={'ok' if one.status == two.status else 'differs'} detail={detail}"
            )
        say("step=B2 result=ok detail=the root of the sign-in host itself, logged only")

    def step_C(self):
        before = len(app_log())
        load_run = Load(login("alice")[0], self.bob)
        counted, logged, (begin, middle, end) = asyncio.run(load_run.run())
        records = [record for record in app_log()[before:] if record["host"].split(":")[0] == "load.lab.test"]

        def checked(record):
            mail = [value for name, value in record["identity"] if name.lower() == "x-auth-request-email"]
            return record["id"] in load_run.right and mail == ["alice@lab.test"]

        loose = sum(not checked(record) for record in records)
        detail = f"at-the-app={len(records)} without-the-check={loose}"
        self.step("C", [*counted, ("all-checked", bool(records) and not loose, detail)])
        load_run.meter.log("lower", begin, middle)
        load_run.meter.log("higher", middle, end)
        self.step("C2", logged)

    def step_E(self):
        if not ENVOY_GATEWAY:
            say("step=E result=skip detail=for Envoy Gateway only")
            return
        forms = {**FORMS, **MORE_FORMS, **CAPITALS}
        checks = [(name, *self.closed(path, "wide", (403, 400))) for name, path in forms.items()]
        for name, path in NEIGHBORS.items():
            got = ask("wide", path, self.alice)
            checks.append((f"passes-{name}", got.passed(), got.brief()))
        self.step("E", checks)

    def step_E2(self):
        if not ENVOY_GATEWAY:
            say("step=E2 result=skip detail=for Envoy Gateway only")
            return
        self.log_forms("E2-short-expression", {**FORMS, **MORE_FORMS, **CAPITALS}, "narrow")
        self.log_forms("E2-plain-prefix", CAPITALS, "app")

    def step_F(self):
        def hits(records):
            """Requests for /admin or below it, by whole path segments."""
            return sum(f"{record['clean']}/".startswith("/admin/") for record in records)

        base = "/shop/api"
        right, none = ask("shop", f"{base}/admin/x", self.alice), ask("shop", f"{base}/admin/x")
        free = ask("shop", f"{base}/open")
        checks = [
            (
                "right-group",
                right.passed() and hits(right.seen) == 1,
                f"{right.brief()} hits-whole-name={hits(right.seen)}",
            ),
            ("no-session", none.refused(302, 303, 307), none.brief()),
            ("open-rule", free.passed() and not hits(free.seen), f"{free.brief()} hits-whole-name={hits(free.seen)}"),
        ]
        for name, form in {**FORMS, **MORE_FORMS, **CAPITALS}.items():
            path = base + form
            for old, new in ADMIN.items():
                path = path.replace(old, new)
            before = len(app_log())
            _, detail = self.closed(path, "shop", signed_in=False)
            records = app_log()[before:]
            # For the log only: any path that starts with /admin.
            wide = sum(record["clean"].startswith("/admin") for record in records)
            loose = sum(record["clean"].lower().startswith("/admin") for record in records)
            raw_paths = ",".join(record["target"] for record in records) or "none"
            detail += f" hits-whole-name={hits(records)} hits={wide} hits-any-case={loose} sent={path} raw={raw_paths}"
            checks.append((name, not hits(records), detail))
        self.step("F", checks)

    def step_G(self):
        token = [("Authorization", "Bearer made-up")]
        spellings = {
            "same-name": objects.IDENTITY,
            "lower-case": [name.lower() for name in objects.IDENTITY],
            "underscore": [name.replace("-", "_") for name in objects.IDENTITY],
            "mixed": [name.replace("-", "_", 1) for name in objects.IDENTITY],
        }
        checks = []
        for name, headers in spellings.items():
            got = ask("plain", "/who", None, [*((header, EVIL) for header in headers), *token])
            arrived = sorted({key.lower() for record in got.seen for key, _ in record["identity"]})
            good = got.refused(400) or (got.passed() and not arrived)
            checks.append((name, good, f"{got.brief()} arrived={','.join(arrived) or 'none'}"))
        self.step("G", checks)
        for host, jar in (("plain", None), ("app", self.alice)):
            got = ask(host, "/who", jar, token)
            arrives = bool(got.seen) and got.seen[0]["authorization"]
            say(f"part=G2/authorization-{host} result=ok detail={got.brief()} arrives={arrives}")
        say("step=G2 result=ok detail=logged only")

    # The parts that are broken on purpose

    def step_D(self):
        if not ENVOY_GATEWAY:
            say("step=D result=skip detail=for Envoy Gateway only")
            return
        for name in objects.BROKEN:
            try:
                self.broken(name)
            except HarnessError as error:
                say(f"part=D/{name} result=skip detail={str(error)[:300]}")
        self.no_controller()
        say("step=D result=ok detail=logged only")

    def who_gets_in(self, name, host, target="/page"):
        for who, jar in (("right-group", self.alice), ("wrong-group", self.bob), ("no-session", None)):
            got = ask(host, target, jar)
            sign_in = (got.header("location") or "").startswith(objects.SIGNIN)
            state = "reached" if got.seen else "ok"
            say(f"part=D/{name}-{who} result={state} detail={got.brief()} to-sign-in={sign_in}")

    def broken(self, name):
        items, host = objects.broken(name), f"{name}.broken"
        canary = objects.route(f"canary-{name}", f"canary-{name}.broken.lab.test", "/")
        try:
            for item in items:
                apply(item)
            for _ in range(40):
                if ask(host).status not in (0, 404):
                    break
                time.sleep(0.5)
            time.sleep(4)  # The route can come before its policy.
            self.who_gets_in(name, host, "/break" if name == "lua-runtime-error" else "/page")
            states = []
            for item in items[1:]:
                status = (get(item["kind"], name, "lab") or {}).get("status", {})
                found = [c for a in status.get("ancestors", []) for c in a.get("conditions", [])]
                shown = [f"{c['type']}={c['status']}({c.get('reason')})" for c in found]
                states.append(f"{item['kind']}:{'+'.join(shown) or 'no-status'}")
            # Does the edge still take the changes of others?
            apply(canary)
            new = "not-seen"
            for _ in range(30):
                if ask(f"canary-{name}.broken").passed():
                    new = "seen"
                    break
                time.sleep(0.5)
            old = ask("app", "/page", self.alice)
            detail = f"other-route:{old.brief()} later-change={new} {' '.join(states)}"
            say(f"part=D/{name}-others result={'ok' if new == 'seen' and old.passed() else 'fail'} detail={detail}")
        finally:
            for item in (*reversed(items), canary):
                meta = item["metadata"]
                api("DELETE", path_of(item["kind"], meta["name"], meta["namespace"]))

    def no_controller(self):
        """Stop the controller, then restart the proxy with no controller. The
        kubelet starts each container again. A configuration that is no YAML
        keeps the controller down."""

        def numbers(part):
            return [number for name, number in Meter.processes() if name == part]

        def listens(port):
            try:
                socket.create_connection(("127.0.0.1", port), 2).close()
            except OSError:
                return False
            return True

        def settle(done):
            for _ in range(120):
                if done():
                    return True
                time.sleep(0.5)
            return False

        controller, proxy = numbers("envoy-gateway"), numbers("envoy")
        if not controller or not proxy:
            say("part=D/controller result=skip detail=the processes of the other containers are not visible")
            return
        config = read("envoy-gateway.yaml")
        write("envoy-gateway.yaml", "stopped: [on purpose")
        try:
            for number in controller:
                os.kill(number, signal.SIGTERM)
            down = settle(lambda: not listens(XDS_PORT))
            time.sleep(4)
            say(f"part=D/controller-stopped result=ok detail=down={down and not listens(XDS_PORT)}")
            self.who_gets_in("controller-stopped", "app")
            for number in proxy:
                os.kill(number, signal.SIGTERM)
            again = settle(lambda: (now := numbers("envoy")) and not set(now) & set(proxy))
            time.sleep(4)
            detail = f"proxy-again={again} controller-down={not listens(XDS_PORT)} port-open={listens(EDGE_PORT)}"
            say(f"part=D/proxy-restarted result=ok detail={detail}")
            self.who_gets_in("proxy-restarted", "app")
        finally:
            write("envoy-gateway.yaml", config)
        begin = time.monotonic()
        for _ in range(240):
            if ask("app", "/page", self.alice).passed():
                break
            time.sleep(0.5)
        say(f"part=D/controller-back result=ok detail=after={time.monotonic() - begin:.0f}s")
        self.who_gets_in("controller-back", "app")


def stop(number, _frame):
    raise HarnessError(f"stopped by signal {number} before the end")


def hold(code):
    """Keep the pod after the end: its logs go with it, and the log of each
    other container says why a run ended in ERROR."""
    signal.signal(signal.SIGTERM, lambda *_: os._exit(code))
    signal.signal(signal.SIGALRM, lambda *_: os._exit(code))
    signal.alarm(int(os.environ.get("LAB_HOLD", "0")) or 1)
    signal.pause()


def main():
    commands = {"setup": setup, "load": load, "eg-envoy": eg_envoy, "test": lambda: Tests().run()}
    name = sys.argv[1]
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGALRM, stop)
    signal.alarm(1500 if name == "test" else 600)
    try:
        commands[name]()
    except Exception as error:  # noqa: BLE001 - each failure here is one of the harness.
        text = " ".join(str(error).split())[:600]
        say(f"result=ERROR detail={name}: {type(error).__name__}: {text}")
        hold(1)
    if name == "test":
        hold(0)


if __name__ == "__main__":
    main()
