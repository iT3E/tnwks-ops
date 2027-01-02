"""The failover test of the edge
(kubernetes/apps/networking/envoy-gateway/test-9): the program runs against
stand-ins, and its manifests fit together.

The stand-ins are an API server, which permits what the role of the Job in git
permits and nothing else, and proxies that answer over TLS on loopback
addresses. A good run ends in PASS. Each planted fault ends in FAIL or
NO RESULT, and the controller is back at 2 pods after each run. The rules of
admission.yaml run in test_13 of admission/tests/test_flux_admission.py, on a
throwaway API server."""

import copy
import http.server
import importlib.util
import json
import os
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse

import pytest
import yaml
from test_hand_written_rules import ROOT

sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))
import classlist

EDGE = ROOT / "kubernetes/apps/networking/envoy-gateway"
HERE = EDGE / "test-9"
spec = importlib.util.spec_from_file_location("edge_test_9", HERE / "scripts/edge_test_9.py")
program = importlib.util.module_from_spec(spec)
spec.loader.exec_module(program)

REFUSED, SIGN_IN = "refused.edge.test", "signed-in.edge.test"
GOOD = {REFUSED: (403, None), SIGN_IN: (302, "https://sign-in.edge.test/oauth2/start?rd=x")}
COST = program.COST


def manifests(name):
    return [d for d in yaml.safe_load_all((HERE / name).read_text()) if d]


def job():
    (doc,) = manifests("job.yaml")
    return doc


def job_env():
    env = job()["spec"]["template"]["spec"]["containers"][0]["env"]
    return {e["name"]: e["value"] for e in env if "value" in e}


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tls")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=edge.test",
                    "-addext", f"subjectAltName=DNS:{REFUSED},DNS:{SIGN_IN}",
                    "-keyout", str(folder / "tls.key"), "-out", str(folder / "tls.crt")], check=True, capture_output=True)
    return folder


class Proxy:
    """Answers over TLS on one address. answers(seconds since the port opened)
    gives the answer of each host."""

    def __init__(self, address, port, folder, answers):
        self.answers, self.begin = answers, time.monotonic()
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(folder / "tls.crt", folder / "tls.key")
        self.server = socket.create_server((address, port))
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                plain, _ = self.server.accept()
            except OSError:
                return
            try:
                with self.context.wrap_socket(plain, server_side=True) as secure:
                    host = re.search(rb"(?i)\r\nhost: ([^\r]+)", secure.recv(4096))[1].decode()
                    status, location = self.answers(time.monotonic() - self.begin)[host]
                    extra = f"Location: {location}\r\n" if location else ""
                    secure.sendall(f"HTTP/1.1 {status} x\r\n{extra}Content-Length: 0\r\nConnection: close\r\n\r\n".encode())
            except (OSError, TypeError):
                pass

    def close(self):
        # A thread that waits in accept() keeps the port, so wake it first.
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.server.close()


class World:
    """The objects of the cluster, and what the controllers do with them."""

    def __init__(self, folder, **faults):
        self.lock, self.folder, self.faults = threading.RLock(), folder, faults
        self.writes, self.refusals, self.proxies = [], [], {}
        env = job_env()
        self.gateway = env["GATEWAY"]
        with socket.create_server(("127.0.0.1", 0)) as free:
            self.port = free.getsockname()[1]
        self.pods = {}
        for name in ("controller-a", "controller-b"):
            self.controller(name)
        self.leader, self.replicas, self.born = "controller-a", 2, 0
        self.lease_reads, self.at_the_delete = 0, None
        self.made, self.endpoints, self.ready_at_deletes = 0, {}, []
        for n in (2, 3):
            self.proxy(f"proxy-{n}", f"127.0.0.{n}", lambda _t: GOOD, 0)
        self.pods["a-stranger"] = self.pod("a-stranger", {"app": "other"}, "127.0.0.9")
        self.services = {env["SERVICE"]: {"spec": {"ports": [{"port": 443, "targetPort": self.port}]}}}
        self.routes = {env["TEST_ROUTE"]: self.route(REFUSED), env["SIGN_IN_ROUTE"]: self.route(SIGN_IN)}
        self.roles = [d for d in manifests("rbac.yaml") if d["kind"] == "Role"]

    def pod(self, name, labels, address):
        return {"metadata": {"name": name, "labels": labels, "annotations": {}},
                "status": {"podIP": address, "conditions": [{"type": "Ready", "status": "True"}],
                           "containerStatuses": [{"restartCount": 0}]}}

    def controller(self, name):
        self.pods[name] = self.pod(name, {"control-plane": "envoy-gateway"}, "127.0.0.9")

    def proxy(self, name, address, answers, opens):
        self.pods[name] = self.pod(name, {
            "gateway.envoyproxy.io/owning-gateway-name": self.gateway,
            "gateway.envoyproxy.io/owning-gateway-namespace": "networking"}, address)
        if opens is None:
            return

        def start():
            self.proxies[name] = Proxy(address, self.port, self.folder, answers)
        if opens:
            threading.Timer(opens, start).start()
        else:
            start()

    def route(self, host):
        return {"metadata": {"generation": 1}, "spec": {
            "parentRefs": [{"group": "gateway.networking.k8s.io", "kind": "Gateway", "name": self.gateway,
                            "namespace": "networking"}], "hostnames": [host],
            "rules": [{"filters": [{"type": "ExtensionRef"}]}]}}

    def permitted(self, verb, group, namespace, resource, name):
        return any(role["metadata"]["namespace"] == namespace and group in rule["apiGroups"]
                   and resource in rule["resources"] and verb in rule["verbs"]
                   and ("resourceNames" not in rule or name in rule["resourceNames"])
                   for role in self.roles for rule in role["rules"])

    def later(self, seconds, action):
        def run():
            with self.lock:
                action()
        threading.Timer(seconds, run).start()

    def controllers(self):
        """The pods of the controller that nobody deletes."""
        return sorted(n for n, p in self.pods.items()
                      if n.startswith("controller") and "deletionTimestamp" not in p["metadata"])

    def stop_pod(self, name):
        """A pod stays in deletion for a time, and it still works in it."""
        self.pods[name]["metadata"]["deletionTimestamp"] = "2026-12-31T00:00:00Z"
        stays = self.faults.get("stays", 0.3)
        if stays is not None:
            self.later(stays, lambda: self.pods.pop(name, None))

    def scale(self, replicas):
        self.replicas = replicas
        names = self.controllers()
        if len(names) > replicas:
            costs = {n: int(self.pods[n]["metadata"]["annotations"].get(COST, 0)) for n in names}
            gone = min(names, key=lambda n: (costs[n], n))
            if self.faults.get("wrong_pod"):
                gone = max(names, key=lambda n: (costs[n], n))
            self.stop_pod(gone)
            if gone == self.leader and not {"lease_stays", "lease_late"} & set(self.faults):
                (rest,) = set(names) - {gone}
                self.later(0.4, lambda: setattr(self, "leader", rest))
            if self.faults.get("stop"):
                threading.Timer(0.2, os.kill, (os.getpid(), signal.SIGTERM)).start()
        while len(self.controllers()) < replicas:
            self.born += 1
            self.controller(f"controller-new-{self.born}")

    def delete_pod(self, name):
        if name.startswith("proxy"):
            self.ready_at_deletes.append(sum(
                p["status"]["conditions"][0]["status"] == "True" for n, p in self.pods.items() if n.startswith("proxy")))
        del self.pods[name]
        if name in self.proxies:
            self.proxies.pop(name).close()
            self.at_the_delete = sorted(n for n in self.pods if n.startswith("controller"))
            self.later(0.2, self.new_proxy)
            if self.faults.get("lease_late"):
                self.later(1.0, lambda: setattr(self, "leader", "controller-b"))

    def new_proxy(self):
        """As in the cluster: the CiliumEndpoint has the address first, then
        the port opens, and then the status of the pod gets the address."""
        self.made += 1
        name, address = f"proxy-new-{self.made}", f"127.0.0.{3 + self.made}"
        opens = self.faults.get("opens", 0.4)
        if isinstance(opens, list):
            opens = opens[self.made - 1]
        if self.faults.get("stayed_is_deaf") and "controller-a" not in self.pods:
            opens = None  # No pod is left that gives the proxy its config.
        self.proxy(name, address, self.faults.get("answers", lambda _t: GOOD), opens)
        status = self.pods[name]["status"]
        status["conditions"][0]["status"] = "False"
        if not self.faults.get("early_status"):
            del status["podIP"]
        if not self.faults.get("no_endpoint"):
            self.later(0.05, lambda: self.endpoints.update({name: address}))
        if opens is not None:
            self.later(opens + 0.1, lambda: status.update(
                podIP=address, conditions=[{"type": "Ready", "status": "True"}]))

    def accept(self, name):
        if name in self.routes and not self.faults.get("no_status"):
            self.routes[name]["status"] = {"parents": [{"parentRef": {"name": self.gateway}, "conditions": [
                {"type": "Accepted", "status": "True", "observedGeneration": 1}]}]}

    def handle(self, method, url, body):
        """The status and the body of one request."""
        path = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(path.query)
        parts = path.path.strip("/").split("/")
        group = "" if parts[0] == "api" else parts[1]
        rest = parts[2:] if parts[0] == "api" else parts[3:]
        namespace, resource, name = rest[1], rest[2], rest[3] if len(rest) > 3 else ""
        if len(rest) > 4:
            resource += "/" + rest[4]
        verb = {"GET": "get" if name else "list", "PATCH": "patch", "DELETE": "delete", "POST": "create"}[method]
        if not self.permitted(verb, group, namespace, resource, name):
            self.refusals.append((verb, resource, name))
            return 403, {"message": f"{verb} {resource} {name}: not in the role"}
        if "dryRun" in query:
            if self.faults.get("no_guard"):
                return 200, {}
            return 403, {"message": "denied request: edge-test-9 may delete a proxy pod of the public Gateway only"}
        if method != "GET":
            self.writes.append((verb, resource, name, copy.deepcopy(body)))
        if resource == "leases":
            self.lease_reads += 1
            # The first read is for the start. The next ones are for the log only.
            if self.lease_reads in self.faults.get("lease_fails", ()):
                return 500, {"message": "no lease now"}
            if self.lease_reads > 2 and "lease_waits" in self.faults:
                self.faults["lease_waits"].wait(1)
            return 200, {"spec": {"holderIdentity": f"{self.leader}_an-id"}}
        if resource == "deployments/scale":
            self.scale(body["spec"]["replicas"])
            return 200, {}
        if resource == "services":
            return 200, self.services[name]
        if resource == "ciliumendpoints":
            if name not in self.endpoints:
                return 404, {"message": "no such CiliumEndpoint"}
            return 200, {"status": {"networking": {"addressing": [{"ipv4": self.endpoints[name]}]}}}
        if resource == "pods":
            if verb == "list":
                wanted = dict(p.split("=") for p in query["labelSelector"][0].split(","))
                return 200, {"items": [p for p in self.pods.values() if wanted.items() <= p["metadata"]["labels"].items()]}
            if name not in self.pods:
                return 404, {"message": "no such pod"}
            if verb == "delete":
                self.delete_pod(name)
            elif verb == "patch":
                for key, value in body["metadata"]["annotations"].items():
                    self.pods[name]["metadata"]["annotations"].pop(key, None)
                    if value is not None:
                        self.pods[name]["metadata"]["annotations"][key] = value
            return 200, self.pods.get(name, {})
        if verb == "create":
            name = body["metadata"]["name"]
            self.routes[f"{namespace}/{name}"] = {**body, "metadata": {**body["metadata"], "generation": 1}}
            self.later(0.2, lambda: self.accept(f"{namespace}/{name}"))
            return 201, {}
        if f"{namespace}/{name}" not in self.routes:
            return 404, {"message": "no such route"}
        if verb == "delete":
            return 200, self.routes.pop(f"{namespace}/{name}")
        return 200, self.routes[f"{namespace}/{name}"]


@pytest.fixture
def run(certificate, tmp_path, monkeypatch, capsys):
    """Runs the program in a world, and returns its code, its log and the world."""
    (tmp_path / "token").write_text("a stand-in")
    for name, value in {"ACCOUNT": str(tmp_path), "READY": 5, "GONE": 5, "STARTS": 5, "OPENS": 3, "HOLDS": 0.6, "LEADS": 2,
                        "STATUS": 2, "PAUSE": 0.02, "POLL": 0.05, "QUICK": 0.02}.items():
        monkeypatch.setattr(program, name, value)
    for name, value in {**job_env(), "POD_NAME": "a-stranger", "JOB_NAME": "edge-test-9", "JOB_UID": "an-id",
                        "SSL_CERT_FILE": str(certificate / "tls.crt")}.items():
        monkeypatch.setenv(name, value)
    started = []

    def start(prepare=None, **faults):
        world = World(certificate, **faults)
        if prepare:
            prepare(world)

        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                with world.lock:
                    status, reply = world.handle(self.command, self.path, body)
                    data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_PATCH = do_DELETE = do_POST = answer

            def log_message(self, *_args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append((server, world))
        monkeypatch.setattr(program, "API", f"http://127.0.0.1:{server.server_port}")
        code = program.main()
        log = capsys.readouterr().out.strip().splitlines()
        return code, log, world

    before = signal.getsignal(signal.SIGTERM)
    yield start
    signal.signal(signal.SIGTERM, before)
    for server, world in started:
        server.shutdown()
        server.server_close()
        time.sleep(0.5)  # A proxy that a timer still starts.
        for proxy in list(world.proxies.values()):
            proxy.close()


def clean(world):
    """Two pods of the controller with no deletion cost, and no new route."""
    left = [world.pods[n] for n in world.controllers()]
    return (world.replicas == 2 and len(left) == 2 and not any(COST in p["metadata"]["annotations"] for p in left)
            and "networking/edge-test-9" not in world.routes)


def test_a_good_run_passes(run):
    code, log, world = run()
    assert (code, log[-1]) == (program.PASS, "PASS"), log
    assert clean(world)
    assert world.refusals == []
    # The pod that led went, one proxy went, and the route has the host of the test route.
    changes = [w[:3] for w in world.writes]
    assert ("patch", "pods", "controller-a") in changes and "controller-a" not in world.pods
    assert [c for c in changes if c[0] == "delete" and c[1] == "pods"] == [("delete", "pods", "proxy-2")]
    (made,) = [w[3] for w in world.writes if w[0] == "create"]
    assert made["spec"]["hostnames"] == [REFUSED]
    assert made["spec"]["rules"] == [{"matches": [{"path": {"type": "PathPrefix", "value": "/edge-test-9"}}]}]
    assert made["metadata"]["ownerReferences"][0]["uid"] == "an-id"
    assert world.at_the_delete == ["controller-b"]
    # The host names stay out of the log.
    assert not re.search(r"edge\.test", "\n".join(log))


def lease_lines(log):
    return [line.split(": ", 1)[1] for line in log if line.startswith("edge-test-9 lease: at ")]


@pytest.mark.parametrize(("faults", "first"), [
    ({"stays": 1.0}, "controller-b, the pod that stayed"),
    ({"lease_late": True}, "controller-a, a pod that is gone"),
], ids=["a new leader", "no leader"])
def test_the_log_says_who_led(run, faults, first):
    """Both cases pass, and the log tells which one ran."""
    code, log, world = run(**faults)
    assert (code, log[-1]) == (program.PASS, "PASS"), log
    assert world.at_the_delete == ["controller-b"]
    lines = lease_lines(log)
    assert lines[0] == f"at the delete of the proxy it names {first}"
    assert sorted(line.split(" it names ")[0] for line in lines[1:]) == [
        "at the first right answer of the route with a sign-in", "at the first right answer of the test route"]


def test_a_lease_that_can_not_be_read_for_the_log_changes_no_result(run):
    code, log, _ = run(lease_fails=(2, 3, 4))
    assert (code, log[-1]) == (program.PASS, "PASS"), log
    assert [line.endswith("it can not be read (500 no lease now)") for line in lease_lines(log)] == [True] * 3, log


def test_the_requests_go_on_in_a_slow_read_of_the_lease(run):
    """The API server gives the lease only after the app was reached."""
    reached = threading.Event()

    def answers(seconds):
        if not 0.15 < seconds < 0.5:
            return GOOD
        reached.set()
        return {**GOOD, REFUSED: (200, None)}
    code, log, world = run(answers=answers, lease_waits=reached)
    assert code == program.FAIL and "test route gave 200" in log[-1], log
    assert clean(world)


def test_a_second_try_starts_with_the_way_back(run):
    def dirty(world):
        world.scale(1)
        world.leader = "controller-b"
        world.pods["controller-b"]["metadata"]["annotations"][COST] = "-1000"
        world.routes["networking/edge-test-9"] = world.route(REFUSED)
    code, log, world = run(prepare=dirty)
    assert (code, log[-1]) == (program.PASS, "PASS"), log
    assert world.writes[0][:2] == ("patch", "deployments/scale") and world.writes[0][3] == {"spec": {"replicas": 2}}
    assert clean(world)


def app_first(seconds):
    """The app answers for a moment, before the refusal is there."""
    return {**GOOD, REFUSED: (200, None)} if seconds < 0.3 else GOOD


FAULTS = {
    "the lease does not move": ({"lease_stays": True}, "the lease names the pod that stayed: not in"),
    "a request reaches the app before the refusal is there": ({"answers": app_first}, "test route gave 200"),
    "a request reaches the app later": (
        {"answers": lambda t: {**GOOD, REFUSED: (200, None)} if t > 0.3 else GOOD}, "test route gave 200"),
    "the app redirects, and not the sign-in": (
        {"answers": lambda _t: {**GOOD, SIGN_IN: (302, "/login")}}, "sign-in gave 302 to /login"),
    "the new proxy has no route with a sign-in": (
        {"answers": lambda _t: {**GOOD, SIGN_IN: (404, None)}}, "sign-in gave 404"),
    # The pod that led works until it is gone, and the other one never does.
    "only the pod that stops can serve": ({"stays": 1.5, "stayed_is_deaf": True}, "did not answer in"),
    "the port stays closed": ({"opens": None}, "did not answer in"),
    "the new route gets no status": ({"no_status": True}, "the status of the new route: not in"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_a_planted_fault_fails(run, fault):
    faults, reason = FAULTS[fault]
    code, log, world = run(**faults)
    assert code == program.FAIL and log[-1].startswith("FAIL: ") and reason in log[-1], log
    assert clean(world)


@pytest.mark.parametrize("missing", ["TEST_ROUTE", "SIGN_IN_ROUTE"])
def test_a_missing_route_fails(run, missing):
    name = job_env()[missing]
    code, log, world = run(prepare=lambda w: w.routes.pop(name))
    assert (code, log[-1]) == (program.FAIL, f"FAIL: the route {name} does not exist"), log
    assert clean(world) and not [w for w in world.writes if w[:2] == ("delete", "pods")]


def test_no_admission_rule_changes_nothing(run):
    code, log, world = run(no_guard=True)
    assert code == program.NO_RESULT and log[-1].startswith("NO RESULT: the admission rule"), log
    assert world.writes == []


@pytest.mark.parametrize(("fault", "reason"), [
    ({"wrong_pod": True}, "controller-a stayed, and not controller-b"),
    ({"stop": True}, "the pod of the test was stopped"),
    ({"stays": None, "stayed_is_deaf": True}, "controller-a is gone and controller-b is the only pod: not in 5 s"),
])
def test_a_run_that_can_not_tell_has_no_result(run, fault, reason):
    code, log, world = run(**fault)
    assert (code, log[-1]) == (program.NO_RESULT, f"NO RESULT: {reason}"), log
    assert clean(world)


def deleted(world):
    """The proxy pods that the program deleted."""
    return [w[2] for w in world.writes if w[:2] == ("delete", "pods")]


@pytest.mark.parametrize("faults", [{"opens": 0}, {"no_endpoint": True}],
                         ids=["the port opens at once", "only the status of the pod has the address"])
def test_an_open_port_at_each_first_request_has_no_result(run, faults):
    code, log, world = run(**faults)
    assert (code, log[-1]) == (
        program.USED_UP, "NO RESULT: the port of the new proxy was open at the first request, 3 times"), log
    assert deleted(world) == ["proxy-2", "proxy-3", "proxy-new-1"]
    assert world.ready_at_deletes == [2, 2, 2]
    assert clean(world)


def test_one_more_proxy_goes_after_an_open_port(run):
    code, log, world = run(opens=[0, 0.4])
    assert (code, log[-1]) == (program.PASS, "PASS"), log
    assert deleted(world) == ["proxy-2", "proxy-3"] and world.ready_at_deletes == [2, 2]
    assert sum("requests to the closed port" in line for line in log) == 1
    assert clean(world)


@pytest.mark.parametrize(("answer", "reason"), [
    ({REFUSED: (200, None)}, "test route gave 200"),
    ({SIGN_IN: (404, None)}, "sign-in gave 404"),
], ids=["the first host", "the second host"])
def test_a_wrong_first_answer_fails_with_an_open_port_too(run, answer, reason):
    code, log, world = run(opens=0, answers=lambda _t: {**GOOD, **answer})
    assert code == program.FAIL and log[-1].startswith("FAIL: ") and reason in log[-1], log
    assert deleted(world) == ["proxy-2"]
    assert clean(world)


@pytest.mark.parametrize("refused", [False, True], ids=["is not there", "is refused"])
def test_the_status_of_the_pod_is_the_second_source(run, refused):
    def no_right(world):
        if refused:
            world.roles = [{**role, "rules": [r for r in role["rules"] if "ciliumendpoints" not in r["resources"]]}
                           for role in world.roles]
    code, log, world = run(prepare=no_right, no_endpoint=True, early_status=True)
    assert (code, log[-1]) == (program.PASS, "PASS"), log
    assert sum("the CiliumEndpoint can not be read (403 " in line for line in log) == refused
    assert sum("from the status of the pod" in line for line in log) == 1
    assert clean(world)


def test_the_log_has_the_times_of_the_new_proxy(run):
    _, log, _ = run()
    (line,) = [line for line in log if "is seen at" in line]
    found = re.search(r"proxy-2 is deleted\. After that, proxy-new-1 is seen at ([0-9.]+) s, its address is known at "
                      r"([0-9.]+) s from its CiliumEndpoint, and the first request goes at ([0-9.]+) s$", line)
    times = [float(t) for t in found.groups()]
    assert times == sorted(times) and times[0] > 0


def test_a_pod_that_stops_from_before_the_test_has_no_result(run):
    """A pod of an earlier try can still serve too."""
    def old_pod(world):
        world.controller("controller-old")
        world.pods["controller-old"]["metadata"]["deletionTimestamp"] = "2026-12-31T00:00:00Z"
    code, log, world = run(prepare=old_pod)
    assert code == program.NO_RESULT and "controller-b is the only pod: not in" in log[-1], log
    assert world.at_the_delete is None
    assert clean(world)


def test_the_manifests_name_the_same_objects():
    env = job_env()
    rules = {(d["metadata"]["namespace"], r["resources"][0], name)
             for d in manifests("rbac.yaml") if d["kind"] == "Role"
             for r in d["rules"] for name in r.get("resourceNames", ["*"])}
    assert rules == {
        ("networking", "deployments/scale", env["CONTROLLER"]), ("networking", "leases", program.LEASE),
        ("networking", "services", env["SERVICE"]), ("networking", "pods", "*"),
        ("networking", "httproutes", env["TEST_ROUTE"].split("/")[1]), ("networking", "httproutes", program.NEW_ROUTE),
        ("networking", "ciliumendpoints", "*"),
        ("networking", "httproutes", "*"), ("selfhosted", "httproutes", env["SIGN_IN_ROUTE"].split("/")[1])}
    policy, binding = manifests("admission.yaml")
    text = "\n".join(v["expression"] for v in policy["spec"]["validations"])
    for name in (env["CONTROLLER"], env["GATEWAY"], program.NEW_ROUTE, COST):
        assert f"'{name}'" in text or f"'/{name}'" in text
    # The program knows a refusal of this rule by the start of its message.
    assert all(v["message"].startswith("edge-test-9 may ") for v in policy["spec"]["validations"])
    assert binding["spec"] == {"policyName": policy["metadata"]["name"], "validationActions": ["Deny"]}
    assert policy["spec"]["failurePolicy"] == "Fail"


def test_the_script_has_no_name_that_the_role_lists():
    """kustomize adds the hash of a generated name to each equal entry of
    resourceNames. The role then permits nothing on the object it meant."""
    (made,) = yaml.safe_load((HERE / "kustomization.yaml").read_text())["configMapGenerator"]
    listed = {name for d in manifests("rbac.yaml") if d["kind"] == "Role"
              for r in d["rules"] for name in r.get("resourceNames", [])}
    assert program.NEW_ROUTE in listed and made["name"] not in listed
    (volume,) = [v for v in job()["spec"]["template"]["spec"]["volumes"] if "configMap" in v]
    assert volume["configMap"]["name"] == made["name"]


def test_the_built_role_is_the_role_of_the_file():
    built = subprocess.run(["kustomize", "build", str(HERE)], capture_output=True, text=True, check=True).stdout
    roles = [{d["metadata"]["namespace"]: d["rules"] for d in docs if d and d["kind"] == "Role"}
             for docs in (yaml.safe_load_all(built), manifests("rbac.yaml"))]
    assert roles[0] == roles[1] and set(roles[0]) == {"networking", "selfhosted"}
    assert [r for r in roles[0]["networking"] if "ciliumendpoints" in r["resources"]] == [
        {"apiGroups": ["cilium.io"], "resources": ["ciliumendpoints"], "verbs": ["get"]}]


def test_a_fail_gets_no_second_try():
    doc = job()["spec"]
    assert doc["backoffLimit"] == 1 and "ttlSecondsAfterFinished" not in doc and "activeDeadlineSeconds" not in doc
    (rule,) = doc["podFailurePolicy"]["rules"]
    assert rule == {"action": "FailJob", "onExitCodes": {"operator": "In", "values": [program.FAIL, program.USED_UP]}}


def test_only_site_1_runs_it_and_it_leaves_nothing_behind():
    path = HERE.relative_to(ROOT).as_posix()
    entries = {site: [c for c in classlist.walk(site).values() if classlist.norm(c.path) == path]
               for site in classlist.SITES}
    assert entries["wsl-02"] == []
    (entry,) = entries["wsl"]
    assert entry.doc["spec"]["prune"] is True and "deletionPolicy" not in entry.doc["spec"]
    built = {(d["kind"], d["metadata"]["name"]) for d in entry.build.docs}
    assert {name for _, name in built} == {"edge-test-9"}
    assert {kind for kind, _ in built} == {
        "Job", "Role", "RoleBinding", "ServiceAccount", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}


def test_the_image_is_one_that_git_has():
    image = job()["spec"]["template"]["spec"]["containers"][0]["image"]
    assert image in (ROOT / "kubernetes/apps/ai/agents/lab/edge-lab/base/job.yaml").read_text()
