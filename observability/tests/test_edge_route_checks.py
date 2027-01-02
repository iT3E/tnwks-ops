"""The check of the public routes
(kubernetes/apps/networking/envoy-gateway/route-checks): the program runs
against stand-ins, and its manifests fit together.

The stand-in of the edge has the routes, the policies, the limits and the
rewrites of git, and it tidies a path as the edge lab saw Envoy do it. The one
of the old edge gives the answers of the same apps with no rule. A good run
ends in PASS, and each planted fault in FAIL or NO RESULT."""

import json
import re
import select
import socket
import ssl
import subprocess
import sys
import threading
import urllib.parse
from functools import cache

import edge_routes
import pytest
import yaml
from test_hand_written_rules import ROOT

EDGE = ROOT / "kubernetes/apps/networking/envoy-gateway"
HERE = EDGE / "route-checks"
LAB = ROOT / "kubernetes/apps/ai/agents/lab/edge-lab"
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))
for folder in (HERE / "scripts", EDGE / "test-9/scripts", LAB / "app/scripts"):
    sys.path.append(str(folder))

import classlist
import edge_route_checks as program

base, harness, services = program.base, program.harness, program.services
DOMAIN, HIDDEN = "edge.test", "hidden"
OLD_HOOK = "production/things-api-old-webhook"
IDLE_CUT = 0.5  # Seconds that stand for the 120 of the Gateway.


def manifests(name):
    return [d for d in yaml.safe_load_all((HERE / name).read_text(encoding="utf-8")) if d]


def job():
    (doc,) = manifests("job.yaml")
    return doc


def job_env():
    env = job()["spec"]["template"]["spec"]["containers"][0]["env"]
    return {e["name"]: e["value"] for e in env if "value" in e}


@cache
def route_file(name, file):
    """A file of a route folder, or None."""
    found = list((ROOT / "kubernetes/apps").rglob(f"routes/{name}/{file}"))
    return yaml.safe_load(found[0].read_text(encoding="utf-8")) if found else None


@pytest.fixture(scope="session")
def git():
    """The public routes of site 1 and their rules, as Flux applies them."""
    text = json.dumps(edge_routes.objects("wsl")).replace("$" + "{SECRET_DOMAIN}", DOMAIN)
    docs = json.loads(text.replace("$" + "{SECRET_PREFIX}", HIDDEN))
    routes, rules = {}, {}
    for doc in docs:
        key = f"{doc['metadata'].get('namespace')}/{doc['metadata']['name']}"
        if doc["kind"] == "HTTPRoute" and any(p["name"] == "public" for p in doc["spec"]["parentRefs"]):
            routes[key] = doc
        elif doc["kind"] == "SecurityPolicy" and doc["spec"]["targetRefs"][0]["kind"] == "HTTPRoute":
            spec = doc["spec"]
            rules[key] = "signed-in" if "extAuth" in spec else spec["authorization"]["defaultAction"]
    return routes, rules


@pytest.fixture(scope="session")
def certificate(tmp_path_factory, git):
    folder = tmp_path_factory.mktemp("tls")
    names = sorted({f"DNS:{program.host_of(r)}" for r in git[0].values()} | {"DNS:edge.test"})
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=edge.test",
                    "-addext", f"subjectAltName={','.join(names)}", "-keyout", str(folder / "tls.key"),
                    "-out", str(folder / "tls.crt")], check=True, capture_output=True)
    return folder


def tidy(target):
    """The path that Envoy routes by, and whether it sends the client there first."""
    path, mark, query = target.partition("?")
    slashes = re.sub(r"(?i)%2f", "/", re.sub(r"(?i)%5c", r"\\", path))
    text = re.sub("%([2-7][0-9A-Fa-f])",
                  lambda m: c if re.fullmatch(r"[\w.~-]", c := chr(int(m[1], 16))) else m[0], slashes)
    parts, names = [], re.sub(r"[/\\]+", "/", text).split("/")[1:]
    for number, name in enumerate(names):
        last = number == len(names) - 1
        if name.partition(";")[0] == "..":
            parts = parts[:-1] + [""] * last
        elif name == ".":
            parts += [""] * last
        else:
            parts.append(name)
    return "/" + "/".join(parts) + mark + query, slashes != path


class Edge:
    """One edge. faults: key, and what is wrong for it."""

    def __init__(self, git, folder, address, port, ports, old=False, **faults):
        (self.routes, self.rules), self.old, self.faults = git, old, faults
        self.ports, self.seen, self.asked = ports, [], 0
        self.sign_in = program.host_of(self.routes[program.SIGN_IN])
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(folder / "tls.crt", folder / "tls.key")
        self.sock = services.serve(address, port, self.serve)

    def fault(self, name, key):
        return key in self.faults.get(name, ())

    def close(self):
        services.shut(self.sock)
        self.sock.close()

    def serve(self, plain):
        try:
            with self.context.wrap_socket(plain, server_side=True) as conn, conn.makefile("rwb") as stream:
                head = services.read_head(stream)
                if head:
                    self.answer(conn, stream, *head)
        except OSError:
            pass

    @staticmethod
    def send(stream, status, headers=(), body=b""):
        head = [f"HTTP/1.1 {status} x", *(f"{k}: {v}" for k, v in headers), f"Content-Length: {len(body)}",
                "Connection: close"]
        stream.write(("\r\n".join(head) + "\r\n\r\n").encode() + body)
        stream.flush()

    def pick(self, host, path):
        """The match that wins: exact, then expression, then prefix, the longest first."""
        plain, found = path.partition("?")[0], []
        for key, route in self.routes.items():
            if program.host_of(route) != host:
                continue
            for rule in route["spec"]["rules"]:
                for match in rule["matches"]:
                    kind, value = match["path"]["type"], match["path"]["value"]
                    if self.fault("letter_case", key):
                        value = value.removeprefix("(?i)")
                    good = {"Exact": plain == value,
                            "RegularExpression": kind[0] == "R" and re.fullmatch(value, plain),
                            "PathPrefix": f"{plain}/".startswith(value.rstrip("/") + "/")}[kind]
                    if good:
                        order = ["PathPrefix", "RegularExpression", "Exact"].index(kind)
                        found.append((order, len(value), key, rule, value))
        return max(found, key=lambda f: f[:2], default=None)

    @staticmethod
    def rewrite(key, rule, value, path):
        plain, mark, query = path.partition("?")
        for item in rule.get("filters", []):
            if item["type"] == "URLRewrite":
                way = item["urlRewrite"]["path"]
                plain = way.get("replaceFullPath") or "/" + plain[len(value):].lstrip("/")
            elif item["type"] == "ExtensionRef":
                swap = route_file(key.partition("/")[2], "rewrite.yaml")["spec"]["urlRewrite"]["path"]["replaceRegexMatch"]
                plain = re.sub(swap["pattern"], swap["substitution"], plain, count=1)
        return plain + mark + query

    @staticmethod
    def policy(key):
        """The limit of a body and the time with no activity, from git."""
        doc = route_file(key.partition("/")[2], "traffic.yaml")
        if doc is None:
            return None, False
        spec = doc["spec"]
        assert spec["mergeType"] == "StrategicMerge"
        limit = spec.get("requestBuffer", {}).get("limit")
        idle = spec.get("timeout", {}).get("http", {}).get("streamIdleTimeout")
        return limit and int(limit.removesuffix("Mi")) * program.MIB, idle == "3600s"

    def body(self, stream, plain):
        if plain.get("transfer-encoding") != "chunked":
            return stream.read(int(plain.get("content-length") or 0))
        data = b""
        for size in iter(lambda: int(stream.readline() or b"0", 16), 0):
            data += stream.read(size)
            stream.readline()
        stream.readline()
        return data

    def answer(self, conn, stream, start, headers):
        method, target = start[0], start[1]
        plain = {k.lower(): v for k, v in headers}
        host, body = plain["host"], self.body(stream, plain)
        if "#" in target:
            return self.send(stream, 400)
        path, first = tidy(target)
        if self.old:
            path, first = target, False
        if first:
            return self.send(stream, 307, [("Location", path)])
        match = self.pick(host, path)
        if match is None:
            return self.send(stream, 404)
        _, _, key, rule, value = match
        if key == "networking/edge-test-public":
            return self.send(stream, 200 if self.fault("lets_in", key) else 403)
        kind = "Allow" if self.old else self.rules[key]
        trusted = [k for k, _ in headers if services.is_identity(k)
                   and self.fault("trusts_underscore" if "_" in k else "trusts", key)]
        if self.fault("asks", key) or kind == "signed-in" and not trusted and not self.fault("lets_in", key):
            server = "other.edge.test" if self.fault("wrong_server", key) else self.sign_in
            back = urllib.parse.quote(f"https://{host}{path}", safe="-._~")
            return self.send(stream, 302, [("Location", f"https://{server}/oauth2/start?rd={back}")])
        if kind == "Deny" and not self.fault("lets_in", key):
            return self.send(stream, 403)
        limit, slow = self.policy(key)
        free = self.fault("no_limit", key) or "transfer-encoding" in plain and self.fault("no_limit_chunked", key)
        if limit and len(body) > limit and not free:
            return self.send(stream, 413)
        path = self.rewrite(key, rule, value, path)
        backend = (rule.get("backendRefs") or [{"name": None, "port": 0}])[0]
        if backend["name"] == "edge-route-checks":
            self.asked += 1
            if self.fault("second_proxy_late", key) and 4 < self.asked <= 12:
                return self.send(stream, 404)
            return self.own(conn, stream, key, backend["port"], method, path, headers, body, slow)
        self.seen.append((key, method, path, len(body)))
        return self.app(stream, key, rule, path)

    def app(self, stream, key, rule, path):
        """The apps, the same on both edges but for a fault."""
        redirect = [f for f in rule.get("filters", []) if f["type"] == "RequestRedirect"]
        if self.fault("down", key):
            return self.send(stream, 502 if self.old else 503)
        if self.fault("other_answer", key):
            return self.send(stream, 200, [("Content-Type", "text/other")])
        if redirect:
            return self.send(stream, 301, [("Location", "https://requests.edge.test/")])
        if key.startswith("production/things-api"):
            known = self.fault("knows_all", key)
            return self.send(stream, 200 if known else 404, [("Content-Type", "text/plain; charset=utf-8")], b"no page\n")
        if key == "production/vaultwarden" and path == "/notifications/hub":
            return self.send(stream, 502 if self.old else 503)
        return self.send(stream, 200, [("Content-Type", "text/html")], b"<p>app</p>")

    def own(self, conn, stream, key, port, method, path, headers, body, slow):
        """To the program itself, with the time limit and the compression."""
        name = next(n for n, p in PORT_OF_SERVICE.items() if p == port)
        if self.fault("unreachable", name):
            return self.send(stream, 503)
        passed = [(k, v) for k, v in headers if self.fault("keeps_headers", key) or not (
            services.is_identity(k) or "_" in k or k.lower() in ("transfer-encoding", "content-length"))]
        if self.fault("cuts_body", key):
            body = body[:1000]
        with socket.create_connection((services.HOST, self.ports[name])) as back:
            lines = [f"{method} {path} HTTP/1.1", *(f"{k}: {v}" for k, v in passed), f"Content-Length: {len(body)}"]
            back.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body)
            begun = False
            wait = None if slow != self.fault("other_idle", key) else IDLE_CUT
            if path != "/quiet":
                got = back.recv(65536)
                wanted = path == "/large" and ("Accept-Encoding", "br") in headers
                packed = wanted and not self.fault("no_brotli", key)
                stream.write(got.replace(b"\r\n", b"\r\nContent-Encoding: br\r\n", 1) if packed else got)
                return stream.flush()
            for _ in range(3):
                if not select.select([back], [], [], wait)[0]:
                    return None if begun else self.send(stream, 504)
                data = back.recv(65536)
                if not data:
                    return None
                begun = True
                conn.sendall(data)
        return None


PORT_OF_SERVICE = {p["name"]: p["port"] for p in manifests("service.yaml")[0]["spec"]["ports"]}


def free_ports(count):
    socks = [socket.create_server(("127.0.0.1", 0)) for _ in range(count)]
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


@pytest.fixture
def run(git, certificate, tmp_path, monkeypatch, capsys):
    servers, listeners, serve = [], [], services.serve

    def go(routes=lambda routes: routes, ingress=True, cafile="tls.crt", old=None, idle=False, late=(), **faults):
        port, *own = free_ports(4)
        hidden = set(late)  # Until the second read.
        ports = dict(zip(program.PORTS, own, strict=True))
        kept = routes(json.loads(json.dumps(git[0])))
        for route in kept.values():
            route["metadata"].setdefault("generation", 1)
            route.setdefault("status", {"parents": [{"parentRef": {"name": "public"}, "conditions": [
                {"type": kind, "status": "True", "observedGeneration": 1} for kind in ("Accepted", "ResolvedRefs")]}]})
        servers.append(Edge(git, certificate, "127.0.0.1", port, ports, **faults))
        if ingress:
            servers.append(Edge(git, certificate, "127.0.0.2", port, ports, old=True, **(old or {})))
        trusted = ssl.create_default_context(cafile=certificate / cafile if cafile else None)

        def api(method, path, body=None):
            assert (method, body) == ("GET", None)
            space = re.fullmatch("/apis/gateway.networking.k8s.io/v1/namespaces/([a-z-]+)/httproutes", path)[1]
            items = [r for key, r in kept.items() if key.startswith(f"{space}/") and key not in hidden]
            if space == "networking" and "never" not in hidden:
                hidden.clear()
            return {"items": items}

        def listen(*args):
            listeners.append(serve(*args))
            return listeners[-1]

        for name, value in {**job_env(), "LAB_WORK": str(tmp_path)}.items():
            monkeypatch.setenv(name, value)
        for module in (harness, services):
            monkeypatch.setattr(module, "WORK", str(tmp_path))
        monkeypatch.setattr(harness, "app_log", harness.AppLog())
        monkeypatch.setattr(services, "serve", listen)
        monkeypatch.setattr(base, "api", api)
        monkeypatch.setattr(base, "trust", lambda cafile=None: trusted)
        monkeypatch.setattr(base, "POLL", 0.05)
        for name, value in {"EDGE": "127.0.0.1", "INGRESS": "127.0.0.2", "PORT": port, "PORTS": ports, "READY": 1.5,
                            "QUIET": 3, "IDLE": (0.4, 2.5), "LARGE": 3 * program.MIB, "pause": lambda: None,
                            "__file__": str(EDGE / "program")}.items():
            monkeypatch.setattr(program, name, value)
        if not idle and "other_idle" not in faults:  # It takes the time that it takes.
            monkeypatch.setattr(program, "quiet", lambda host: "not asked")
        code = program.main()
        log = capsys.readouterr().out
        # The log names no host, and not the path that the routes hold only at run time.
        hook = program.sample(git[0][OLD_HOOK]["spec"]["rules"][0]["matches"][0])
        assert not re.search(rf"edge\.test|{HIDDEN}|https?:|{re.escape(hook)}|/hook", log), "the log holds a host or a path"
        return code, log.splitlines(), servers

    yield go
    for server in servers:
        server.close()
    for sock in listeners:
        services.shut(sock)
        sock.close()


def test_a_good_run_passes(run, git):
    code, log, (edge, old) = run(idle=True)
    assert (code, log[-1]) == (base.PASS, "PASS"), log
    listed = [line for line in log if re.match(r"edge-route-checks [a-z-]+/", line)]
    assert len(listed) == int(job_env()["ROUTES"]) + 1  # And the test route of the Gateway.
    assert any("1 of 3 paths with no app" in line for line in listed)
    assert "edge-route-checks routes: 25 routes are accepted" in log
    # What the apps got: one body, at a path that no app has, and else a GET.
    posts = [seen for seen in edge.seen if seen[1] != "GET"]
    assert posts == [("production/things-api", "POST", f"/{program.NAME}", program.MIB - 1024)]
    assert {seen[1] for seen in old.seen} == {"GET"} and len(old.seen) < 30
    assert not any(seen[2].startswith("/oauth2/start") for seen in edge.seen + old.seen)
    guarded = {key for key, rule in git[1].items() if rule != "Allow"}
    assert not guarded & {seen[0] for seen in edge.seen}
    assert len([seen for seen in edge.seen if seen[0] == "production/things-api"]) == 1 + 2 + len(program.KNOWN) + 1


def without(key):
    return lambda routes: {k: v for k, v in routes.items() if k != key}


def changed(key, change):
    def go(routes):
        change(routes[key])
        return routes
    return go


def stranger(routes):
    twin = json.loads(json.dumps(routes["production/mealie"]))
    twin["metadata"]["name"] = "stranger"
    return routes | {"production/stranger": twin}


SHOP, ADMIN, COPY = "production/things-api", "production/things-api-admin", "networking/edge-checks-shop"
OWN, LONG = "networking/edge-checks", "networking/edge-checks-long"
FAILS = {
    "a sign-in is gone": ({"lets_in": ["selfhosted/plausible"]}, "selfhosted/plausible"),
    "a group route is open": ({"lets_in": ["agents-household/openclaw-public"]}, "agents-household/openclaw-public"),
    "a made-up header opens a route": ({"trusts": ["production/packing-api"]}, "production/packing-api"),
    "one with an underscore does": ({"trusts_underscore": ["production/sites-private"]}, "production/sites-private"),
    "the redirect goes to another server": ({"wrong_server": ["selfhosted/plausible"]}, "selfhosted/plausible"),
    "a closed route is open": (
        {"lets_in": ["home-automation/home-assistant-mcp-refused"]}, "home-automation/home-assistant-mcp-refused"),
    "the Gateway refuses nothing": ({"lets_in": ["networking/edge-test-public"]}, "networking/edge-test-public"),
    "an open route asks for a sign-in": ({"asks": ["production/mealie"]}, "production/mealie"),
    "an open route has another answer": ({"other_answer": ["monitoring/alloy"]}, "monitoring/alloy"),
    "an app is down on the new edge only": ({"down": ["production/wizarr"]}, "production/wizarr"),
    "a route is missing": ({"routes": without("production/ombi")}, "end"),
    "a route is not accepted": ({"routes": changed("production/ombi", lambda r: r.update(status={}))}, "end"),
    "the status is of an older form": (
        {"routes": changed("production/ombi", lambda r: r["metadata"].update(generation=2))}, "end"),
    "a route has no row": ({"routes": stranger}, "end"),
    "the copy reads capital letters": ({"letter_case": [f"{COPY}-admin"]}, "shop copy"),
    "the shop reads capital letters": ({"letter_case": [ADMIN]}, "shop"),
    "the admin path of the shop is open": ({"lets_in": [ADMIN]}, f"{ADMIN}, shop"),
    "no limit on the shop": ({"no_limit": [SHOP]}, "shop limit"),
    "no limit on the copy of the shop": ({"no_limit": [COPY]}, "shop copy limit"),
    "no limit on the copy of the admin route": ({"no_limit": [f"{COPY}-admin"]}, "shop-admin copy limit"),
    "no limit with no length": ({"no_limit_chunked": [SHOP]}, "shop limit"),
    "a made-up header arrives": ({"keeps_headers": [OWN]}, "identity"),
    "no Brotli with a merged policy": ({"no_brotli": [LONG]}, "brotli"),
    "a large body is cut": ({"cuts_body": [LONG]}, "large body"),
    "no time limit": ({"other_idle": [OWN]}, "idle time"),
    "the merged time limit is not there": ({"other_idle": [LONG]}, "idle time"),
}


@pytest.mark.parametrize("fault", FAILS)
def test_a_planted_fault_fails(run, fault):
    how, where = FAILS[fault]
    code, log, _ = run(**how)
    assert (code, log[-1]) == (base.FAIL, f"FAIL: {where}"), log


@pytest.mark.parametrize("name", program.OWN)
def test_the_program_waits_for_its_own_routes(run, name):
    """Flux can make the Job before the routes."""
    code, log, _ = run(late=[f"networking/{name}"], idle=True)
    assert (code, log[-1]) == (base.PASS, "PASS"), log


def test_the_program_waits_for_each_proxy(run):
    """One good answer for each route can be the work of one proxy alone."""
    code, log, _ = run(second_proxy_late=[f"networking/{name}" for name in program.OWN])
    assert (code, log[-1]) == (base.PASS, "PASS"), log


def test_the_idle_check_leaves_no_timer(run):
    run(other_idle=[LONG])
    assert not [t for t in threading.enumerate() if isinstance(t, threading.Timer) and not t.finished.is_set()]


def test_a_wrong_certificate_fails(run):
    code, log, _ = run(cafile=None)
    assert code == base.FAIL and "code 18" in "".join(log)


UNKNOWN = {
    "the old edge does not answer": ({"ingress": False}, "auth/onboard"),
    "its own route never comes": ({"late": [OWN, "never"]}, "end"),
    "an app is down": ({"down": ["production/wizarr"], "old": {"down": ["production/wizarr"]}}, "production/wizarr"),
    "the program gets no request": ({"unreachable": ["shop"]}, "own routes"),
    "the shop knows each path": (
        {"knows_all": [SHOP], "old": {"knows_all": [SHOP]}}, "shop, shop limit"),
}


@pytest.mark.parametrize("fault", UNKNOWN)
def test_a_run_that_can_not_tell_has_no_result(run, fault):
    how, where = UNKNOWN[fault]
    code, log, _ = run(**how)
    assert code == base.NO_RESULT and log[-1].startswith("NO RESULT: ") and where in log[-1], log


def test_a_closed_route_that_opens_gets_one_request(run):
    key = "home-automation/home-assistant-mcp-refused"
    _, _, (edge, _) = run(lets_in=[key])
    assert [seen[0] for seen in edge.seen].count(key) == 1


def test_the_forms_stop_at_the_first_one_that_gets_through(run):
    _, _, (edge, _) = run(lets_in=[ADMIN])
    # The two paths of the route itself, and the first form.
    assert [seen[0] for seen in edge.seen].count(ADMIN) == 2


@pytest.mark.parametrize("how", [{"no_limit": [COPY]}, {"no_limit_chunked": [COPY]}, {"unreachable": ["shop"]}])
def test_the_shop_gets_no_body_before_the_limit_of_the_copy_passed(run, how):
    code, log, (edge, old) = run(**how)
    assert code != base.PASS
    assert f"{program.NAME} shop limit: NO RESULT: not asked, because the limit of the copy did not pass" in log
    assert {seen[1] for seen in edge.seen + old.seen} == {"GET"}


def test_the_program_reads_the_rule_list():
    text = (EDGE / "rules.yaml").read_text(encoding="utf-8")
    for site, spaces in yaml.safe_load(text).items():
        assert program.rule_list(text, site) == {f"{s}/{n}": r for s, rows in spaces.items() for n, r in rows.items()}
    with pytest.raises(base.NoResult):
        program.rule_list("wsl:\n  a: {b: open}\n")


def test_each_route_has_a_path_to_ask(git):
    routes, _ = git
    for key, route in routes.items():
        assert all(path.startswith("/") for path in program.paths(key, route))
    with pytest.raises(base.NoResult):
        program.sample({"path": {"type": "RegularExpression", "value": "/a(b|c)"}})


def test_the_copy_of_the_shop_is_a_copy():
    for name, copy in (("things-api", program.OWN[2]), ("things-api-admin", program.OWN[3])):
        cut = program.CUTS["shop-admin" if name.endswith("admin") else "shop"]
        for folder in (name, copy):
            assert route_file(folder, "traffic.yaml")["spec"]["requestBuffer"] == {"limit": f"{cut // program.MIB}Mi"}
        assert route_file(name, "rewrite.yaml")["spec"] == route_file(copy, "rewrite.yaml")["spec"]
        (one,), (other,) = (route_file(folder, "httproute.yaml")["spec"]["rules"] for folder in (name, copy))
        assert one["matches"] == other["matches"]
    times = [route_file(folder, "traffic.yaml")["spec"]["timeout"] for folder in (program.OWN[1], "home-assistant-app")]
    assert times[0] == times[1]


def test_the_manifests_name_the_same_objects(git):
    env, routes = job_env(), git[0]
    spaces = env["NAMESPACES"].split()
    assert spaces == sorted({key.partition("/")[0] for key in routes})
    asked = [key for key in routes if key.partition("/")[2] not in (*program.OWN, "edge-test-public")]
    assert int(env["ROUTES"]) == len(asked)
    account, role, *bindings = manifests("rbac.yaml")
    (rule,) = role["rules"]
    assert rule == {"apiGroups": ["gateway.networking.k8s.io"], "resources": ["httproutes"], "verbs": ["list"]}
    assert [b["metadata"]["namespace"] for b in bindings] == spaces
    who = {"kind": "ServiceAccount", "name": account["metadata"]["name"], "namespace": account["metadata"]["namespace"]}
    for binding in bindings:
        assert (binding["kind"], binding["roleRef"]["name"]) == ("RoleBinding", role["metadata"]["name"])
        assert binding["subjects"] == [who]
    pod = job()["spec"]["template"]
    assert pod["spec"]["serviceAccountName"] == who["name"]
    (service,) = manifests("service.yaml")
    assert service["spec"]["selector"].items() <= pod["metadata"]["labels"].items()
    assert program.PORTS == PORT_OF_SERVICE
    assert {program.OWN[i]: routes[f"networking/{program.OWN[i]}"]["spec"]["rules"][0]["backendRefs"][0]["port"]
            for i in range(4)} == dict(zip(program.OWN, (8080, 8080, 8081, 8082), strict=True))


def test_a_fail_gets_no_second_try():
    doc = job()["spec"]
    assert doc["backoffLimit"] == 1 and "ttlSecondsAfterFinished" not in doc
    (rule,) = doc["podFailurePolicy"]["rules"]
    assert rule == {"action": "FailJob", "onExitCodes": {"operator": "In", "values": [base.FAIL]}}


def test_only_site_1_runs_it_and_it_leaves_nothing_behind():
    path = HERE.relative_to(ROOT).as_posix()
    entries = {site: [c for c in classlist.walk(site).values() if classlist.norm(c.path) == path]
               for site in classlist.SITES}
    assert entries["wsl-02"] == []
    (entry,) = entries["wsl"]
    assert entry.doc["spec"]["prune"] is True and "deletionPolicy" not in entry.doc["spec"]
    # This reader does not fill in the name of the policy of a route.
    assert {d["metadata"]["name"] for d in entry.build.docs} == {program.NAME, *program.OWN, "route"}


def test_the_program_has_the_files_that_it_imports():
    (maps,) = yaml.safe_load((HERE / "kustomization.yaml").read_text(encoding="utf-8"))["configMapGenerator"]
    names = [(HERE / file).resolve() for file in maps["files"]]
    assert all(name.is_file() for name in names)
    assert {name.name for name in names} == {
        "edge_route_checks.py", "edge_test_9.py", "harness.py", "objects.py", "services.py", "rules.yaml"}
    assert sum(name.stat().st_size for name in names) < 900_000


def test_the_image_is_one_that_git_has():
    image = job()["spec"]["template"]["spec"]["containers"][0]["image"]
    assert image in (LAB / "base/job.yaml").read_text(encoding="utf-8")


def test_the_stand_in_tidies_a_path_as_the_lab_saw_it():
    first = {name for name, path in program.forms().items() if tidy(path)[1]}
    assert len(first) == 14
    ends = {name for name, path in program.forms().items()
            if re.fullmatch(r"(?i)/things/api/admin(/.*)?", tidy(path)[0].partition("?")[0])}
    assert ends == set(program.forms()) - program.KNOWN - program.INVALID
