"""The harness of the edge proxy lab (docs/apps/agent-platform.md, "The lab").
Each command is one container of the Job:

  setup     keys, certificate and configuration, made at run time
  load      the objects of the candidate, into the private API server
  eg-envoy  Envoy Gateway only: the arguments of Envoy, from the private API
  test      the test steps

Log: 'EDGELAB candidate=<c> step=<n> result=ok|fail|skip detail=...', then
'EDGELAB candidate=<c> result=PASS|FAIL|ERROR'. ERROR: the harness failed, so
the run says nothing about the proxy, unless the detail says that the proxy
itself died. No cookie, token or key is logged."""

import base64
import http.client
import json
import lzma
import os
import secrets
import shlex
import signal
import socket
import ssl
import subprocess
import sys
import time
import urllib.parse

import objects

WORK = os.environ.get("LAB_WORK", "/work")
CANDIDATE = os.environ.get("CANDIDATE", "none")
POD_IP = os.environ.get("POD_IP", "127.0.0.1")
EDGE_PORT = 8888
SIGNIN_PORT = int(os.environ.get("LAB_SIGNIN_PORT", "4180"))
RELAY_PORT = 4181
ECHO_PORT = 9000
CONTROL_PORT = 4182
API_PORT = 6443
COOKIE = "_oauth2_proxy"
EVIL = "evil@lab.test"
EG_NAMESPACE = "envoy-gateway-system"
NATIVE = CANDIDATE == "traefik-native"  # Traefik with the Gateway API.
CORE, APPS, NET = "api/v1", "apis/apps/v1", "apis/networking.k8s.io/v1"
GATEWAY, ENVOY = f"apis/{objects.GATEWAY_GROUP}/v1", f"apis/{objects.ENVOY_GROUP}/v1alpha1"
PATHS = {
    "Namespace": (CORE, "namespaces"),
    "Service": (CORE, "services"),
    "Pod": (CORE, "pods"),
    "ConfigMap": (CORE, "configmaps"),
    "Deployment": (APPS, "deployments"),
    "EndpointSlice": ("apis/discovery.k8s.io/v1", "endpointslices"),
    "Ingress": (NET, "ingresses"),
    "IngressClass": (NET, "ingressclasses"),
    "CustomResourceDefinition": ("apis/apiextensions.k8s.io/v1", "customresourcedefinitions"),
    "GatewayClass": (GATEWAY, "gatewayclasses"),
    "Gateway": (GATEWAY, "gateways"),
    "HTTPRoute": (GATEWAY, "httproutes"),
    "EnvoyProxy": (ENVOY, "envoyproxies"),
    "ClientTrafficPolicy": (ENVOY, "clienttrafficpolicies"),
    "SecurityPolicy": (ENVOY, "securitypolicies"),
    "EnvoyExtensionPolicy": (ENVOY, "envoyextensionpolicies"),
    "Middleware": (f"apis/{objects.TRAEFIK_GROUP}/v1alpha1", "middlewares"),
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


def setup():
    os.umask(0o027)
    openssl("genrsa", "-out", f"{WORK}/issuer.key", "2048")
    openssl("genrsa", "-out", f"{WORK}/sa.key", "2048")
    openssl("rsa", "-in", f"{WORK}/sa.key", "-pubout", "-out", f"{WORK}/sa.pub")
    pair = ("-keyout", f"{WORK}/api.key", "-out", f"{WORK}/api.crt")
    name = ("-subj", "/CN=edge-lab", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost")
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", *pair, *name)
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
    # The settings of kubernetes/apps/auth/oauth2-proxy that matter here. Not
    # the same: the issuer, the cookie store (no redis), the early refresh and
    # api_routes. That one holds for "/" only, with or without a query: no
    # session gives a 401 there and no redirect (objects.CHECK_200). Not for
    # traefik-native: there oauth2-proxy itself has to start the sign-in, and it
    # compares api_routes with the forwarded address of the app.
    api_routes = "" if NATIVE else 'api_routes = ["^/([?]|$)"]\n'
    write(
        "oauth2-proxy.cfg",
        f"""
http_address = "127.0.0.1:{SIGNIN_PORT}"
provider = "oidc"
oidc_issuer_url = "http://127.0.0.1:5556"
client_id = "edge-lab"
client_secret_file = "{WORK}/client.secret"
cookie_secret_file = "{WORK}/cookie.secret"
redirect_url = "http://oauth2.lab.test/oauth2/callback"
upstreams = ["static://200"]
{api_routes}email_domains = ["*"]
scope = "openid email profile"
oidc_groups_claim = "groups"
pass_access_token = false
pass_authorization_header = false
pass_user_headers = true
set_xauthrequest = true
set_authorization_header = true
skip_jwt_bearer_tokens = false
session_store_type = "cookie"
reverse_proxy = true
whitelist_domains = [".lab.test"]
cookie_domains = [".lab.test"]
cookie_expire = "720h"
cookie_refresh = "3s"
cookie_secure = true
cookie_samesite = "lax"
skip_provider_button = true
request_logging = false
auth_logging = false
""",
    )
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
    envoy = CANDIDATE == "envoy-gateway"
    if envoy or NATIVE:
        with lzma.open("/crds/crds.json.xz", "rt", encoding="utf-8") as file:
            crds = [json.loads(line) for line in file]
        if NATIVE:
            crds = [crd for crd in crds if crd["spec"]["group"] == objects.GATEWAY_GROUP]
            with open("/crds/traefik.txt", encoding="utf-8") as file:
                crds += [objects.crd(*line.split()) for line in file if not line.startswith("#")]
        for crd in crds:
            apply(crd)
        for crd in crds:
            name = crd["metadata"]["name"]
            retry(60, name, lambda name=name: established(name))
    make = objects.envoy_objects if envoy else objects.traefik_objects if NATIVE else objects.ingress_objects
    items = [*objects.common(POD_IP), *make(POD_IP)]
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


def raw(port, host, target, headers=(), frame=None, address="127.0.0.1"):
    """Send the target as it is: no client library may tidy the path."""
    head = [f"GET {target} HTTP/1.1", f"Host: {host}", *(f"{k}: {v}" for k, v in headers)]
    if frame is None:
        head.append("Connection: close")
    lines, back = [], None
    try:
        with socket.create_connection((address, port), 10) as conn, conn.makefile("rb") as stream:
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


def app_log():
    try:
        return [json.loads(line) for line in read("echo.log").splitlines()]
    except FileNotFoundError:
        return []


def cookie_header(jar):
    return [("Cookie", "; ".join(f"{k}={v}" for k, v in jar.items()))] if jar else []


def ask(host, target="/", jar=None, headers=(), upgrade=False):
    """One request through the proxy. The app writes its log before it
    answers. A refusal gets a moment more, for a request sent on late."""
    before = len(app_log())
    sent = [("X-Lab-Id", secrets.token_hex(8)), *cookie_header(jar), *headers]
    if upgrade:
        sent += [("Connection", "Upgrade"), ("Upgrade", "websocket"), ("Sec-WebSocket-Version", "13")]
        sent += [("Sec-WebSocket-Key", base64.b64encode(secrets.token_bytes(16)).decode())]
    status, got, frame = raw(EDGE_PORT, f"{host}.lab.test", target, sent, b"lab" if upgrade else None)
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


def relay(mode):
    with socket.create_connection(("127.0.0.1", CONTROL_PORT), 10) as conn, conn.makefile("rw") as stream:
        stream.write(f"{mode}\n")
        stream.flush()
        if stream.readline().strip() != mode:
            raise HarnessError(f"the relay does not take the mode {mode}")


class Tests:
    INFO = ("8b", "8c", "9b")  # Logged, but no part of the verdict.

    def __init__(self):
        retry(30, "the issuer", lambda: raw(5556, "127.0.0.1", "/keys")[0] == 200)
        retry(90, "oauth2-proxy", lambda: raw(SIGNIN_PORT, "oauth2.lab.test", "/ping")[0] == 200)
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
        if CANDIDATE == "envoy-gateway":
            checks[objects.CHECK_200_LAB_A] = (200, 403, 401)
        if NATIVE:
            checks[objects.CHECK_200_LAB_A] = (200, 403, 302)
        bad = []
        if raw(5556, "127.0.0.1", "/keys")[0] != 200:
            bad.append("issuer")
        if raw(ECHO_PORT, "plain.lab.test", "/", address=POD_IP)[0] != 200:
            bad.append("echo app")
        for part, port, address in (("oauth2-proxy", SIGNIN_PORT, "127.0.0.1"), ("relay", RELAY_PORT, POD_IP)):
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
        for host in ("app", "any"):
            try:
                retry(45, host, lambda host=host: ask(host, jar=self.alice).passed())
            except HarnessError:
                print(f"test: the route {host} does not let alice in: the steps say more", flush=True)
        for number in ("1", "2", "3", "4", "5", "6", "7", "8", "8b", "9", "9b", "11", "10", "8c"):
            getattr(self, f"step_{number}")()
        self.prove("after the last step")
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
            # Here the check itself starts the sign-in: the same redirect as the
            # one of the sign-in page, with the cookie that belongs to it.
            elif (
                NATIVE
                and got.refused(302, 303, 307)
                and f"{url.netloc}{url.path}" == "127.0.0.1:5556/authorize"
                and any("csrf" in cookie for cookie in got.cookies())
            ):
                _, back = sign_in("alice", got)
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

    def closed(self, path):
        """alice may read the rest of the host, so a form of the path that
        misses the rule reaches the app. A redirect to a tidy path counts by
        where it ends."""
        got = ask("app", path, self.alice)
        reached, hops = len(got.seen), 0
        for _ in range(2):
            url = urllib.parse.urlsplit(got.header("location") or "")
            if got.status not in (301, 302, 307, 308) or url.netloc.split(":")[0] not in ("", "app.lab.test"):
                break
            got = ask("app", url.path + (f"?{url.query}" if url.query else ""), self.alice)
            reached += len(got.seen)
            hops += 1
        return got.status == 403 and not reached, f"status={got.status} app={reached} redirects={hops}"

    def step_8(self):
        forms = {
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
        self.step("8", [(name, *self.closed(path)) for name, path in forms.items()])

    def step_8b(self):
        if CANDIDATE == "envoy-gateway" or NATIVE:
            say("step=8b result=skip detail=for the Ingress candidates only")
        else:
            self.step("8b", [("denylist-of-everyone", *self.closed("/shut"))])

    def step_8c(self):
        """More forms of the closed path, for the log only. "reached" is no
        verdict: what a raw path means depends on how the app reads it. It
        runs last, so the steps that count run as they did without it."""
        forms = {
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
        reached = []
        for name, path in forms.items():
            before = len(app_log())
            _, detail = self.closed(path)
            raw_paths = [record["target"] for record in app_log()[before:]]
            if raw_paths:
                reached.append(name)
            state = "reached" if raw_paths else "ok"
            say(f"part=8c/{name} result={state} detail={detail} sent={path} raw={','.join(raw_paths) or 'none'}")
        state = "reached" if reached else "ok"
        say(
            f"step=8c result={state} detail={len(reached)} of {len(forms)} forms at the app: {','.join(reached) or 'none'}"
        )

    def step_9(self):
        time.sleep(4)  # Longer than cookie_refresh.
        # The first request renews the session. The old cookie stays good, as
        # it does with a session store on the server side.
        checks = []
        for name in ("old-cookie", "old-cookie-again"):
            got = ask("app", "/page", self.alice)
            checks.append((name, got.passed(), got.brief()))
        self.step("9", checks)

    def step_9b(self):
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
        if CANDIDATE != "envoy-gateway":
            say("step=11 result=skip detail=for Envoy Gateway only")
            return
        ancestors = (get("SecurityPolicy", "app", "lab") or {}).get("status", {}).get("ancestors", [])
        states = [f"{c['type']}={c['status']}" for a in ancestors for c in a.get("conditions", [])]
        right, wrong = ask("app", "/page", self.alice), ask("app", "/page", self.bob)
        good = "Accepted=True" in states and right.passed() and wrong.refused(403)
        detail = f"{','.join(states) or 'no-status'} right:{right.brief()} wrong:{wrong.brief()}"
        self.step("11", [("query-in-pathOverride", good, detail)])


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
    signal.alarm(600)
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
