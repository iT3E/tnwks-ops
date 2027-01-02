"""The routes of the public Gateway answer as the rule list says.

The Job edge-route-checks runs this once, from inside the cluster, through the
Service of the public Gateway. It has no session and changes nothing.

  routes    Each public route is Accepted and has a row in the rule list, and
            its host has a good certificate. A route with a sign-in gives the
            redirect to it, also with made-up identity headers. A closed one
            gives 403. An open one gives the answer that its Ingress gives.
  shop      The two routes of the shop, with the forms of a path from the edge
            lab: first on a copy of the pair in front of this program, which
            sees the path that an app gets, then on the pair itself.
  limits    A body just over the limit gives 413, with and without a length.
            The copy also has the limit of the admin route, which nobody
            reaches on the pair itself without a session.
  own       Routes in front of this program: made-up identity headers do not
            arrive, Brotli, a large body, and the time with no activity.

A line names a route by namespace and name, never by host or path. The last
line is PASS, or FAIL or NO RESULT. FAIL: the edge did something else than the
list above. NO RESULT: a check could not run, so it says nothing about the
edge. The exceptions, the API calls and the exit codes are those of test 9
(../../test-9), and the forms, the raw requests and the app those of the lab."""

import base64
import os
import re
import signal
import socket
import ssl
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import edge_test_9 as base
import harness
import objects
import services

NAME = "edge-route-checks"
EDGE = os.environ.get("EDGE", "")
INGRESS = os.environ.get("INGRESS", "")
PORT = 443
GATEWAY = "public"
OWN = ("edge-checks", "edge-checks-long", "edge-checks-shop", "edge-checks-shop-admin")
PORTS = {"own": 8080, "shop": 8081, "shop-admin": 8082}  # service.yaml
SIGN_IN = "auth/oauth2-proxy-public"
SHOP, SHOP_PATH = "production/things-api", "/things/api"
# The page of this path starts no sign-in. The path of the route itself would.
PATHS = {SIGN_IN: "/oauth2/auth"}
# The forms that reach the app, each as another path than /admin.
KNOWN = {"parameter", "capital-parameter", "encoded-semicolon", "double-encoded-slash", "double-encoded-letter",
         "empty-segment-parameter"}
INVALID = {"fragment"}  # No valid path: 400.

READY = 300  # Seconds for each route to get its status.
QUIET = 150  # An answer after this time, on a route with 120 s and on one with 3600 s.
IDLE = (110, 140)  # When the edge ends the first of them.
LATE = threading.Event()  # Set when the late answers may go out.
MIB = 1048576
LARGE = 128 * MIB
CUTS = {"shop": 1 * MIB, "shop-admin": 12 * MIB}


def say(step, text):
    print(f"{NAME} {step}: {text}", flush=True)


def pause():
    """Before each request, so that no app sees a burst."""
    time.sleep(0.5)


class Results:
    """Runs each check to its end, and keeps what did not pass."""

    def __init__(self):
        self.failed, self.unknown = [], []

    def run(self, name, check, *args):
        try:
            text, kept = check(*args) or "ok", None
        except base.Fail as problem:
            text, kept = f"FAIL: {problem}", self.failed
        except base.NoResult as problem:
            text, kept = f"NO RESULT: {problem}", self.unknown
        except Exception as problem:  # noqa: BLE001 - its text can hold a host, so only its type is said
            text, kept = f"NO RESULT: {type(problem).__name__}", self.unknown
        say(name, text)
        if kept is not None:
            kept.append(name)
        return kept is None


# Requests.

def ask(host, path, headers=(), address=None):
    """One GET with the path as it is, and the answer without its body."""
    pause()
    status, found, _ = harness.raw(PORT, host, path, [("User-Agent", NAME), *headers], address=address or EDGE,
                                   tls=base.trust())
    return harness.Answer(status, found)


def talk(host, method, path, headers=(), body=(), timeout=30):
    """One request with a body, or with a late answer. Returns the answer, what
    came after its head, and how many seconds it took."""
    head = [f"{method} {path} HTTP/1.1", f"Host: {host}", f"User-Agent: {NAME}", *(f"{k}: {v}" for k, v in headers)]
    pause()
    begin, data = time.monotonic(), b""
    try:
        with (socket.create_connection((EDGE, PORT), 10) as plain,
              base.trust().wrap_socket(plain, server_hostname=host) as conn):
            conn.settimeout(timeout)
            conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1"))
            try:
                for part in body:
                    conn.sendall(part)
            except OSError:
                pass  # The edge can answer before it has all of the body.
            for piece in iter(lambda: conn.recv(65536), b""):
                data += piece
    except OSError:
        pass
    top, _, rest = data.partition(b"\r\n\r\n")
    lines = top.decode("latin-1").split("\r\n")
    pairs = [(k.strip().lower(), v.strip()) for k, _, v in (line.partition(":") for line in lines[1:])]
    status = int(lines[0].split()[1]) if lines[0].startswith("HTTP/") else 0
    return harness.Answer(status, pairs), rest, time.monotonic() - begin


def post(host, path, size, chunked=False):
    def body():
        for part in filter(None, [*[65536] * (size // 65536), size % 65536]):
            yield b"%x\r\n%s\r\n" % (part, b"x" * part) if chunked else b"x" * part
        if chunked:
            yield b"0\r\n\r\n"
    length = ("Transfer-Encoding", "chunked") if chunked else ("Content-Length", str(size))
    return talk(host, "POST", path, [("Connection", "close"), length], body())[0]


def shape(answer):
    """What has to be the same on both edges. A page can have a new body each time."""
    return answer.status, answer.header("content-type"), (answer.header("location") or "").partition("?")[0]


def signs_in(answer, server, back=None):
    """The redirect to the sign-in server, with the URL to come back to."""
    start, _, url = (answer.header("location") or "").partition("?rd=")
    return answer.status == 302 and start == f"https://{server}/oauth2/start" and (
        back is None or url == urllib.parse.quote(back, safe="-._~"))


def forged(spelling, group):
    """Identity headers that a client made up, in one of the spellings of the lab."""
    return [(name, group if "groups" in name.lower() else harness.EVIL) for name in harness.SPELLINGS[spelling]]


# The rule list and the routes.

def rule_list(text, site="wsl"):
    """The rows of a site in rules.yaml. The image has no YAML reader, and the
    list has one form only."""
    rules, now, space = {}, None, None
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line == "---":
            continue
        found = re.fullmatch(r'( {0}| {2}| {4})"?([\w.-]+)"?:(?: ([\w -]+))?', line)
        if not found:
            raise base.NoResult("the rule list has a line of a new form")
        depth, name, rule = len(found[1]), found[2], found[3]
        if depth == 0:
            now = name
        elif depth == 2:
            space = name
        elif now == site:
            rules[f"{space}/{name}"] = rule
    return rules


def sample(match):
    """A path that a match of a route takes. For an expression, a path below
    it that no app has."""
    kind, value = match["path"]["type"], match["path"]["value"]
    if kind != "RegularExpression":
        return value
    path = value.removeprefix("(?i)").removesuffix("$").replace("[^/]+", NAME)
    for tail in ("(?:/(.*))?", "(/.*)?"):
        if path.endswith(tail):
            path = f"{path.removesuffix(tail)}/{NAME}"
    if not re.fullmatch(value, path):
        raise base.NoResult("a path of a new form")
    return path


def paths(key, route):
    if key in PATHS:
        return [PATHS[key]]
    return [sample(match) for rule in route["spec"]["rules"] for match in rule["matches"]]


def ready(route):
    """The controller has accepted the present form of the route."""
    return any(parent["parentRef"]["name"] == GATEWAY
               and {c["type"] for c in parent["conditions"] if c["status"] == "True"
                    and c.get("observedGeneration") == route["metadata"]["generation"]} >= {"Accepted", "ResolvedRefs"}
               for parent in route.get("status", {}).get("parents", []))


def live_routes():
    """Each route of the public Gateway, by namespace and name."""
    found = {}
    for space in os.environ["NAMESPACES"].split():
        for item in base.api("GET", base.ROUTES.format(space))["items"]:
            if any(parent["name"] == GATEWAY for parent in item["spec"]["parentRefs"]):
                found[f"{space}/{item['metadata']['name']}"] = item
    return found


def host_of(route):
    return route["spec"]["hostnames"][0]


def certificate(host):
    """An error of the check holds the host name, so it is not said."""
    try:
        with (socket.create_connection((EDGE, PORT), 10) as plain,
              base.trust().wrap_socket(plain, server_hostname=host)):
            return
    except ssl.SSLCertVerificationError as problem:
        raise base.Fail(f"the certificate (code {problem.verify_code})") from None
    except OSError as problem:
        raise base.Fail(f"no TLS connection ({type(problem).__name__})") from None


# The checks of one route.

def signed_in(host, path, server, group):
    for what, headers in (("no session", ()), ("made-up headers", forged("same-name", group)),
                          ("made-up headers with underscores", forged("underscore", group))):
        got = ask(host, path, headers)
        if not signs_in(got, server, f"https://{host}{path}"):
            raise base.Fail(f"{what}: {got.status}, and not the redirect to the sign-in")


def closed(host, path):
    for form in (path, path.upper()):  # The second only if the first one is closed.
        got = ask(host, form)
        if got.status != 403:
            raise base.Fail(f"{got.status}, and not 403")


def is_open(host, path, server):
    """True if the app answered, and False if it is down on both edges."""
    new, old = ask(host, path), ask(host, path, address=INGRESS)
    if signs_in(new, server):
        raise base.Fail("it asks for a sign-in")
    if new.status >= 500 and old.status >= 500:
        return False
    if old.status == 0 or old.status >= 500:
        raise base.NoResult(f"the Ingress gives {old.status}, so there is nothing to compare")
    if shape(new) != shape(old):
        same = ", with another type or target" if new.status == old.status else ""
        raise base.Fail(f"{new.status}, and its Ingress gives {old.status}{same}")
    return True


def one_route(key, route, rule, server):
    if rule is None:
        raise base.Fail("no row in the rule list")
    host, asked = host_of(route), paths(key, route)
    kind, _, group = rule.partition(" ")
    certificate(host)
    if kind == "open":
        up = [is_open(host, path, server) for path in asked]
        if not any(up):
            raise base.NoResult("its app is down on both edges")
        down = f", {up.count(False)} of {len(up)} paths with no app on both edges" if False in up else ""
        return f"open, as its Ingress{down}"
    for path in asked:
        if kind in ("signed-in", "group"):
            signed_in(host, path, server, group or "admins")
        elif rule in ("closed", "refused"):
            closed(host, path)
        else:
            raise base.NoResult("a rule of a new form")
    return rule


# The shop.

def forms():
    return {name: path.replace("/shop/api", SHOP_PATH, 1) for name, path in harness.admin_forms().items()}


def follow(host, path):
    """The edge sends some forms to their tidy path first."""
    got = ask(host, path)
    for _ in range(2):
        url = urllib.parse.urlsplit(got.header("location") or "")
        if got.status not in (301, 302, 307, 308) or url.netloc.partition(":")[0] not in ("", host):
            break
        got = ask(host, url.path + (f"?{url.query}" if url.query else ""))
    return got


def is_admin(record):
    return f"{record['clean']}/".lower().startswith("/admin/")


def copy_forms(host):
    """Where each form ends, and with which path."""
    wrong = []
    for name, path in forms().items():
        before = len(harness.app_log())
        got = follow(host, path)
        seen = harness.app_log()[before:]
        if name in INVALID:
            good = got.status == 400 and not seen
        else:
            app = "shop" if name in KNOWN else "shop-admin"
            good = [r["app"] for r in seen] == [app] and is_admin(seen[0]) == (app == "shop-admin")
        if not good:
            wrong.append(f"{name} ({got.status}, at {', '.join(r['app'] for r in seen) or 'no app'})")
    if wrong:
        raise base.Fail(f"{len(wrong)} forms: {'; '.join(wrong)}")
    return f"{len(forms())} forms, and {len(KNOWN)} of them reach the open route as another path than /admin"


def unknown_page(host):
    """The answer of the app of the shop to a path that it does not have."""
    got = ask(host, f"{SHOP_PATH}/{NAME}")
    if got.status != 404:
        raise base.NoResult(f"the app gives {got.status} to a path that it does not have")
    return shape(got)


def live_forms(host, server):
    """With no session, each form gets the sign-in or the unknown page. After
    the first form that gets something else, no other one goes out."""
    page = unknown_page(host)
    for name, path in forms().items():
        got = follow(host, path)
        good = (got.status == 400 if name in INVALID else shape(got) == page if name in KNOWN
                else signs_in(got, server))
        if not good:
            raise base.Fail(f"the form {name} gave {got.status}")
    return f"{len(forms())} forms: {len(KNOWN)} reach the app, which has no such path, and the others do not"


def over(host, path, limit):
    for text, chunked in (("", False), (" with no length", True)):
        got = post(host, path, limit + 1024, chunked)
        if got.status != 413:
            raise base.Fail(f"a body over the limit{text} gave {got.status}")


def copy_limit(host, app):
    path = SHOP_PATH + ("/admin" if app == "shop-admin" else "") + f"/{NAME}"
    size = CUTS[app] - 1024
    got = post(host, path, size)
    if got.header("x-lab-body") != str(size):
        raise base.Fail(f"a body under the limit gave {got.status}")
    before = len(harness.app_log())
    over(host, path, CUTS[app])
    if len(harness.app_log()) != before:
        raise base.Fail("a body over the limit reached the app")
    return f"{CUTS[app] // MIB} MiB"


def live_limit(host):
    """The app has no such path, so it keeps nothing."""
    page, path = unknown_page(host), f"{SHOP_PATH}/{NAME}"
    over(host, path, CUTS["shop"])
    got = post(host, path, CUTS["shop"] - 1024)
    if shape(got) != page:
        raise base.Fail(f"a body under the limit gave {got.status}")
    return f"{CUTS['shop'] // MIB} MiB"


def not_asked():
    raise base.NoResult("not asked, because the limit of the copy did not pass")


# The routes of this program.

class App(services.Echo):
    """The app of the lab, with one answer that comes late."""

    name = "own"

    def answer(self, stream, start, headers):
        if start[1] != "/quiet":
            return super().answer(stream, start, headers)
        upgrade = any(name.lower() == "upgrade" for name, _ in headers)
        if upgrade:
            stream.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
            stream.flush()
        LATE.wait()
        stream.write(b"\x81\x04late" if upgrade else
                     b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\nConnection: close\r\n\r\nlate")
        stream.flush()
        return False


def reachable(host):
    """Each proxy of the edge has the routes and the endpoints of this pod: a
    connection goes to any of them, so it asks for five good rounds in a row."""
    up = ("/edge-checks/up", "/edge-checks/long/up", f"{SHOP_PATH}/up", f"{SHOP_PATH}/admin/up")
    base.wait(READY, "the routes of this program",
              lambda: all(ask(host, path).status == 200 for _ in range(5) for path in up), base.NoResult)


def identity(host):
    for spelling in harness.SPELLINGS:
        before = len(harness.app_log())
        got = ask(host, "/edge-checks/who", forged(spelling, "admins"))
        seen = harness.app_log()[before:]
        if any(record["identity"] for record in seen):
            raise base.Fail(f"a made-up header arrived ({spelling})")
        if got.status not in (200, 400):
            raise base.Fail(f"{got.status} ({spelling})")
    return f"none of {len(objects.IDENTITY)} headers arrives, in {len(harness.SPELLINGS)} spellings"


def brotli(host):
    for name, path in (("Gateway", "/edge-checks/large"), ("merged", "/edge-checks/long/large")):
        got = ask(host, path, [("Accept-Encoding", "br")])
        if (got.status, got.header("content-encoding")) != (200, "br"):
            raise base.Fail(f"not on the route with the {name} policy ({got.status})")
    return "with the policy of the Gateway, and with a merged one"


def large(host):
    got = post(host, "/edge-checks/long/large", LARGE)
    if got.header("x-lab-body") != str(LARGE):
        raise base.Fail(f"{got.status}, and not all of it arrived")
    return f"{LARGE // MIB} MiB arrived, on a route with a merged policy"


def quiet(host):
    """Four requests at the same time: an answer that comes late, and a
    WebSocket that is silent, on each of the two routes."""
    upgrade = [("Connection", "Upgrade"), ("Upgrade", "websocket"), ("Sec-WebSocket-Version", "13"),
               ("Sec-WebSocket-Key", base64.b64encode(os.urandom(16)).decode())]
    asked = {(path, kind): (host, "GET", f"/edge-checks{path}/quiet", head, (), QUIET + 30)
             for path in ("", "/long") for kind, head in (("answer", [("Connection", "close")]), ("socket", upgrade))}
    LATE.clear()
    timer = threading.Timer(QUIET, LATE.set)
    with base.ThreadPoolExecutor(len(asked)) as pool:
        got = {key: pool.submit(talk, *args) for key, args in asked.items()}
        timer.start()
    timer.cancel()
    LATE.set()
    text = []
    for (path, kind), future in got.items():
        answer, rest, seconds = future.result()
        late = rest.endswith(b"late")
        good = late and seconds > IDLE[1] if path else not late and IDLE[0] <= seconds <= IDLE[1] and (
            answer.status in ((101,) if kind == "socket" else (408, 504)))
        text.append(f"{kind} {'with 3600 s' if path else 'with 120 s'}: {answer.status}, "
                    f"{'complete' if late else 'cut'} after {seconds:.0f} s")
        if not good:
            raise base.Fail(text[-1])
    return "; ".join(text)


def test(results):
    rules = rule_list(Path(__file__).with_name("rules.yaml").read_text(encoding="utf-8"))
    wanted = int(os.environ["ROUTES"])
    found, own_keys = {}, {f"{base.NAMESPACE}/{name}" for name in OWN}  # Flux can make them after this Job.

    def asked():
        return [key for key in found if rules.get(key) != "refused" and key.partition("/")[2] not in OWN]

    def look():
        found.clear()
        found.update(live_routes())
        return len(asked()) >= wanted and found.keys() >= own_keys and all(map(ready, found.values()))

    try:
        base.wait(READY, "the status of each route", look)
    except base.Fail:
        late = sorted(key for key, route in found.items() if not ready(route))
        if len(asked()) >= wanted and not late:
            raise base.NoResult("the routes of this program are not there") from None
        raise base.Fail(f"{len(asked())} of {wanted} routes, not accepted: {', '.join(late) or 'none'}") from None
    if len(asked()) != wanted:
        raise base.Fail(f"{len(asked())} routes, and not {wanted}")
    say("routes", f"{wanted} routes are accepted")

    server, shop = host_of(found[SIGN_IN]), host_of(found[SHOP])
    own = host_of(found[f"{base.NAMESPACE}/{OWN[0]}"])
    for key, route in sorted(found.items()):
        if key.partition("/")[2] not in OWN:
            results.run(key, one_route, key, route, rules.get(key), server)
    limit = False
    if results.run("own routes", reachable, own):
        if results.run("shop copy", copy_forms, own):
            results.run("shop", live_forms, shop, server)
        passed = {app: results.run(f"{app} copy limit", copy_limit, own, app) for app in CUTS}
        limit = passed["shop"]
        results.run("identity", identity, own)
        results.run("brotli", brotli, own)
        results.run("large body", large, own)
        results.run("idle time", quiet, own)
    results.run("shop limit", *((live_limit, shop) if limit else (not_asked,)))
    return "all checks ran"


def main():
    signal.signal(signal.SIGTERM, base.stop)
    results = Results()
    for name, port in PORTS.items():
        services.serve(services.HOST, port, type("Named", (App,), {"name": name}))
    results.run("end", test, results)
    if results.failed:
        code, line = base.FAIL, f"FAIL: {', '.join(results.failed)}"
    elif results.unknown:
        code, line = base.NO_RESULT, f"NO RESULT: {', '.join(results.unknown)}"
    else:
        code, line = base.PASS, "PASS"
    print(line, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
