"""One of the two controller pods of the edge is enough when a proxy restarts.

The Job edge-test-9 runs this once, on the live pods of the public Gateway:

  guard     The admission rule of this account is on: it refuses a delete of
            a pod that is no proxy (a dry run of this pod).
  start     The controller has 2 ready pods, and so has the Gateway. A proxy
            that runs answers 403 on the test route, and sends a request with
            no session to the sign-in.
  one       The pod that leads gets the lowest deletion cost, and the
            controller goes to 1 pod. So the pod that leads goes. A pod that
            stops can still serve a proxy, so the test waits until it does
            not exist.
  proxy     One proxy pod is deleted. The new one gets requests from before
            its port opens. Its first answer, and each later one, is the 403
            of the test route and the redirect of the route with a sign-in.
            Its address comes from its CiliumEndpoint: the status of a pod
            has no address before its containers run. If the port is open at
            the first request all the same, and the answers are right, the
            test can not tell. It then waits for 2 ready proxies and deletes
            one more, 3 in one run at most.
            The log says which pod the lease names at the delete and at the
            first right answer of each host. That is no rule: a new leader
            and no leader are both valid.
  lease     The lease names the pod that stayed.
  route     A new route gets its status, which only the pod that leads writes.
  end       The controller goes back to 2 pods, and the new route goes away.
            This runs after an error too, and at the start of each try.

The last line is PASS, or FAIL or NO RESULT with the reason. FAIL: the edge
did something else than the list above. NO RESULT: the test could not run, so
it says nothing about the edge. The names of the objects come from the
environment (job.yaml), and the host names from the routes."""

import http.client
import json
import os
import signal
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://kubernetes.default.svc"
ACCOUNT = "/var/run/secrets/kubernetes.io/serviceaccount"
NAMESPACE = "networking"
LEASE = "5b9825d2.gateway.envoyproxy.io"  # The name that Envoy Gateway gives it.
NEW_ROUTE = "edge-test-9"
COST = "controller.kubernetes.io/pod-deletion-cost"
PODS = f"/api/v1/namespaces/{NAMESPACE}/pods"
ENDPOINTS = f"/apis/cilium.io/v2/namespaces/{NAMESPACE}/ciliumendpoints"
ROUTES = "/apis/gateway.networking.k8s.io/v1/namespaces/{}/httproutes"
PASS, FAIL, NO_RESULT = 0, 10, 11  # job.yaml: no second try after a FAIL,
USED_UP = 12  # and none after a NO RESULT that used each delete of a proxy.

READY = 180  # Seconds until 2 pods are ready.
GONE = 180  # Until the pod that led does not exist: 10 s of grace (the chart), then the clean-up of the node.
STARTS = 90  # Until a new proxy pod has an address.
OPENS = 120  # Until the new proxy answers both hosts.
HOLDS = 10  # The new proxy keeps the right answers for this long.
LEADS = 60  # Until the lease names the other pod: it has to expire first.
STATUS = 60  # Until the new route has its status.
PAUSE = 0.05  # Between two requests to the new proxy.
KNOCK = 0.2  # For one connection, until the new proxy has answered.
DELETES = 3  # Proxy pods in one run at most.
QUICK = 0.05  # Between two reads of the address of the new proxy.
POLL = 1.0  # Between two reads of the API.


class Fail(Exception):
    """The edge did not do what the test asks for."""


class NoResult(Exception):
    """The test could not run."""


class PortOpen(NoResult):
    """The first request to the new proxy came after its port was open."""


class UsedUp(NoResult):
    """That happened at each delete that one run may do."""


class Refused(Exception):
    """An answer of the API server that is not a success."""

    def __init__(self, status, message):
        super().__init__(f"{status} {message}")
        self.status, self.message = status, message


def say(step, text):
    print(f"edge-test-9 {step}: {text}", flush=True)


def trust(cafile=None):
    """TLS 1.2 or 1.3, with a certificate that a public authority or cafile
    signed."""
    context = ssl.create_default_context(cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def api(method, path, body=None):
    request = urllib.request.Request(API + path, method=method,
                                     data=None if body is None else json.dumps(body).encode())
    with open(f"{ACCOUNT}/token", encoding="utf-8") as token:
        request.add_header("Authorization", "Bearer " + token.read().strip())
    request.add_header("Content-Type", "application/merge-patch+json" if method == "PATCH" else "application/json")
    context = trust(f"{ACCOUNT}/ca.crt") if API.startswith("https:") else None
    try:
        with urllib.request.urlopen(request, context=context, timeout=10) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        text = error.read().decode(errors="replace")
        try:
            text = json.loads(text)["message"]
        except (ValueError, KeyError, TypeError):
            pass
        raise Refused(error.code, text) from None


def wait(seconds, what, look, error=Fail, pause=None):
    """What look returns, as soon as it is true. A read that fails is read
    again until the time is over."""
    end, last = time.monotonic() + seconds, ""
    while True:
        try:
            found = look()
            if found:
                return found
            last = ""
        except (OSError, Refused) as problem:
            last = f" ({problem})"
        if time.monotonic() > end:
            raise error(f"{what}: not in {seconds} s{last}")
        time.sleep(POLL if pause is None else pause)


def pods(selector, stopping=False):
    """The pods that nobody deletes, by name. With stopping, the pods in
    deletion too."""
    items = api("GET", f"{PODS}?labelSelector={urllib.parse.quote(selector)}")["items"]
    return {p["metadata"]["name"]: p for p in items if stopping or not p["metadata"].get("deletionTimestamp")}


def controllers(stopping=False):
    return pods("control-plane=envoy-gateway", stopping)


def exists(name):
    try:
        api("GET", f"{PODS}/{name}")
    except Refused as problem:
        if problem.status != 404:
            raise
        return False
    return True


def proxies():
    return pods(f"gateway.envoyproxy.io/owning-gateway-name={os.environ['GATEWAY']},"
                f"gateway.envoyproxy.io/owning-gateway-namespace={NAMESPACE}")


def ready(pod):
    return any(c["type"] == "Ready" and c["status"] == "True" for c in pod.get("status", {}).get("conditions", []))


def two_ready(look):
    found = look()
    return found if len(found) == 2 and all(map(ready, found.values())) else None


def restarts(name):
    return [c["restartCount"] for c in api("GET", f"{PODS}/{name}")["status"].get("containerStatuses", [])]


def holder():
    """The pod that leads: the identity is <pod>_<id>."""
    lease = api("GET", f"/apis/coordination.k8s.io/v1/namespaces/{NAMESPACE}/leases/{LEASE}")
    return (lease["spec"].get("holderIdentity") or "").split("_")[0]


def note(when, stayed):
    """Which pod the lease names now, for the log only."""
    try:
        name = holder()
        text = f"names {name or 'nobody'}" + (
            ", the pod that stayed" if name == stayed else ", a pod that is gone" if name else "")
    except (OSError, ValueError, http.client.HTTPException, Refused) as problem:
        text = f"can not be read ({problem})"
    say("lease", f"at {when} it {text}")


def scale(replicas):
    api("PATCH", f"/apis/apps/v1/namespaces/{NAMESPACE}/deployments/{os.environ['CONTROLLER']}/scale",
        {"spec": {"replicas": replicas}})


def route(reference):
    namespace, name = reference.split("/")
    try:
        return api("GET", f"{ROUTES.format(namespace)}/{name}")
    except Refused as problem:
        if problem.status == 404:
            raise Fail(f"the route {reference} does not exist") from None
        raise


def endpoint(name):
    """The address in the CiliumEndpoint of a pod, or None. Cilium starts to
    write it when it makes the network of the pod, which is before a container
    of the pod can start. The kubelet writes the address to the status of the
    pod only after it has started the containers."""
    try:
        found = api("GET", f"{ENDPOINTS}/{name}")
    except Refused as problem:
        if problem.status == 404:
            return None
        raise
    networking = (found.get("status") or {}).get("networking") or {}
    return next((a["ipv4"] for a in networking.get("addressing") or [] if a.get("ipv4")), None)


def fresh(before, seen, refusals):
    """The name of the new proxy pod, its address, and where that is from.
    seen gets the time of the first look at the pod. A refused read of the
    CiliumEndpoint goes to refusals, and to the log once."""
    for name, pod in proxies().items():
        if name in before:
            continue
        seen.setdefault(name, time.monotonic())
        address = None
        try:
            address = endpoint(name)
        except Refused as problem:
            if not refusals:
                say("proxy", f"the CiliumEndpoint can not be read ({problem})")
            refusals.append(problem)
        if address:
            return name, address, "its CiliumEndpoint"
        if pod["status"].get("podIP"):
            return name, pod["status"]["podIP"], "the status of the pod"
    return None


def ask(address, port, host, patience=1):
    """One request: (status, location), or (None, what happened)."""
    try:
        plain = socket.create_connection((address, port), timeout=patience)
    except OSError as problem:
        return None, f"closed ({type(problem).__name__})"
    try:
        with trust().wrap_socket(plain, server_hostname=host) as secure:
            secure.settimeout(5)
            client = http.client.HTTPConnection(address, port)
            client.sock = secure
            client.request("GET", "/", headers={"Host": host, "Connection": "close", "User-Agent": "edge-test-9"})
            answer = client.getresponse()
            return answer.status, answer.getheader("Location") or ""
    except ssl.SSLCertVerificationError as problem:
        raise Fail(f"the certificate: {problem.verify_message}") from None
    except (OSError, http.client.HTTPException) as problem:
        return None, f"no answer ({type(problem).__name__})"
    finally:
        plain.close()


def right(kind, status, location):
    if kind == "test route":
        return status == 403
    # An app can redirect too, so the target has to be the sign-in server.
    return status == 302 and urllib.parse.urlsplit(location).path.startswith("/oauth2/")


def shown(status, detail):
    if status is None:
        return detail
    return f"{status} to {urllib.parse.urlsplit(detail).path}" if detail else str(status)


def watch(address, port, hosts, first):
    """Ask the new proxy from before its port opens, until each host has had
    its right answer for some time. The first wrong answer is a FAIL, also
    when the port was open at the first request. Only a refused connection
    shows a closed port. It calls first at the first right answer of a host,
    and first must not wait."""
    begin, closed, early, seen, last = time.monotonic(), 0, False, {}, {}
    while True:
        for kind, host in hosts.items():
            status, detail = ask(address, port, host, 1 if seen else KNOCK)
            now = time.monotonic() - begin
            if (status, detail) != last.get(kind):
                say("proxy", f"{kind}: {shown(status, detail)} at {now:.1f} s")
                last[kind] = (status, detail)
            if status is None:
                if kind in seen:
                    raise Fail(f"the new proxy stopped to answer: {kind}, {detail}")
                closed += detail == "closed (ConnectionRefusedError)"
                continue
            if not right(kind, status, detail):
                raise Fail(f"the {kind} gave {shown(status, detail)} on the new proxy")
            early = early or not closed
            if kind not in seen:
                seen[kind] = now
                first(kind)
        if early and len(seen) == len(hosts):
            raise PortOpen("the port of the new proxy was open at the first request")
        if len(seen) == len(hosts) and now - max(seen.values()) > HOLDS:
            return closed, max(seen.values())
        if len(seen) < len(hosts) and now > OPENS:
            raise Fail(f"the new proxy did not answer in {OPENS} s: {', '.join(sorted(set(hosts) - set(seen)))}")
        time.sleep(PAUSE)


def accepted():
    """The new route has the status of its present form from the controller."""
    found = route(f"{NAMESPACE}/{NEW_ROUTE}")
    return any(c["type"] == "Accepted" and c["status"] == "True"
               and c.get("observedGeneration") == found["metadata"]["generation"]
               for parent in found.get("status", {}).get("parents", [])
               if parent.get("parentRef", {}).get("name") == os.environ["GATEWAY"]
               for c in parent.get("conditions", []))


def new_route(model):
    """A second route on the host of the test route, for one path. It has no
    policy and no backend, so no request to it reaches anything. It belongs to
    the Job, so it also goes when the Job goes."""
    return {
        "apiVersion": "gateway.networking.k8s.io/v1", "kind": "HTTPRoute",
        "metadata": {"name": NEW_ROUTE, "namespace": NAMESPACE, "ownerReferences": [
            {"apiVersion": "batch/v1", "kind": "Job", "name": os.environ["JOB_NAME"], "uid": os.environ["JOB_UID"]}]},
        "spec": {
            "parentRefs": [p for p in model["spec"]["parentRefs"] if p["name"] == os.environ["GATEWAY"]],
            "hostnames": model["spec"]["hostnames"],
            "rules": [{"matches": [{"path": {"type": "PathPrefix", "value": f"/{NEW_ROUTE}"}}]}]},
    }


def guard():
    """The rule of admission.yaml is what limits this account to the pods of
    the test, so nothing starts before it refuses a delete of this pod."""
    def refuses():
        try:
            api("DELETE", f"{PODS}/{os.environ['POD_NAME']}?dryRun=All")
        except Refused as problem:
            if "edge-test-9 may" in problem.message:
                return True
            raise
        return False
    wait(LEADS, "the admission rule of this account", refuses, NoResult)
    say("guard", "the admission rule is on")


def back():
    """The state from before the test: 2 pods of the controller with no
    deletion cost, and no new route."""
    wait(READY, "the scale back to 2", lambda: scale(2) or True, NoResult)

    def removed():
        try:
            api("DELETE", f"{ROUTES.format(NAMESPACE)}/{NEW_ROUTE}")
        except Refused as problem:
            if problem.status != 404:
                raise
        return True
    wait(READY, "the end of the new route", removed, NoResult)
    found = wait(READY, "2 ready pods of the controller", lambda: two_ready(controllers), NoResult)
    for name, pod in found.items():
        if COST in pod["metadata"].get("annotations", {}):
            api("PATCH", f"{PODS}/{name}", {"metadata": {"annotations": {COST: None}}})
    return found


def renew(port, hosts, other):
    """Delete one proxy pod, and ask the new one."""
    before = wait(READY, "2 ready proxy pods", lambda: two_ready(proxies))
    old, seen, refusals = min(before), {}, []
    note("the delete of the proxy", other)
    api("DELETE", f"{PODS}/{old}")
    begin = time.monotonic()
    name, address, source = wait(STARTS, "a new proxy pod with an address",
                                 lambda: fresh(before, seen, refusals), pause=QUICK)
    known = time.monotonic()
    # The lease is read beside the requests: a slow read must not hide a wrong answer.
    with ThreadPoolExecutor() as beside:
        say("proxy", f"{old} is deleted. After that, {name} is seen at {seen[name] - begin:.2f} s, its address is known "
            f"at {known - begin:.2f} s from {source}, and the first request goes at {time.monotonic() - begin:.2f} s")
        closed, opened = watch(address, port, hosts, lambda kind: beside.submit(
            note, f"the first right answer of the {kind}", other))
    say("proxy", f"{closed} requests to the closed port, then the right answers from {opened:.1f} s on")


def test():
    found = back()
    leader = holder()
    if leader not in found:
        raise NoResult(f"the lease names {leader or 'nobody'}, which is not a pod of the controller")
    (other,) = set(found) - {leader}
    before = wait(READY, "2 ready proxy pods", lambda: two_ready(proxies))
    service = api("GET", f"/api/v1/namespaces/{NAMESPACE}/services/{os.environ['SERVICE']}")
    port = next((p["targetPort"] for p in service["spec"]["ports"] if p["port"] == 443), None)
    if not isinstance(port, int):
        raise NoResult(f"the Service {os.environ['SERVICE']} has no port 443 with a number as its target")
    model = route(os.environ["TEST_ROUTE"])
    hosts = {"test route": model["spec"]["hostnames"][0],
             "route with a sign-in": route(os.environ["SIGN_IN_ROUTE"])["spec"]["hostnames"][0]}
    old = min(before)
    for kind, host in hosts.items():
        status, detail = ask(before[old]["status"]["podIP"], port, host)
        if status is None or not right(kind, status, detail):
            raise Fail(f"before the test, the {kind} gave {shown(status, detail)}")
    say("start", f"{leader} leads, {other} does not, and the proxies are {', '.join(sorted(before))}")

    api("PATCH", f"{PODS}/{leader}", {"metadata": {"annotations": {COST: "-1000"}}})
    scale(1)
    wait(GONE, "the controller goes to 1 pod", lambda: len(controllers()) == 1, NoResult)
    (stayed,) = controllers()
    if stayed != other:
        raise NoResult(f"{stayed} stayed, and not {other}")
    alone = f"{leader} is gone and {other} is the only pod"
    wait(GONE, alone, lambda: not exists(leader) and set(controllers(stopping=True)) == {other}, NoResult)
    starts = restarts(other)
    say("one", alone)

    for number in range(1, DELETES + 1):
        try:
            renew(port, hosts, other)
            break
        except PortOpen as problem:
            say("proxy", f"delete {number} of {DELETES}: {problem}")
    else:
        raise UsedUp(f"the port of the new proxy was open at the first request, {DELETES} times")

    wait(LEADS, "the lease names the pod that stayed", lambda: holder() == other)
    say("lease", f"it names {other}")
    api("POST", ROUTES.format(NAMESPACE), new_route(model))
    wait(STATUS, "the status of the new route", accepted)
    say("route", "the new route is Accepted")
    if set(controllers(stopping=True)) != {other} or restarts(other) != starts:
        raise NoResult("another pod of the controller ran in the time of the test")


def stop(_number, _frame):
    raise NoResult("the pod of the test was stopped")


def attempt(step):
    """The code and the last line of a step."""
    try:
        step()
    except Fail as problem:
        return FAIL, f"FAIL: {problem}"
    except UsedUp as problem:
        return USED_UP, f"NO RESULT: {problem}"
    except NoResult as problem:
        return NO_RESULT, f"NO RESULT: {problem}"
    except Exception as problem:  # noqa: BLE001 - a fault of this program or of the API
        return NO_RESULT, f"NO RESULT: {type(problem).__name__}: {problem}"
    return PASS, "PASS"


def main():
    signal.signal(signal.SIGTERM, stop)
    code, line = attempt(guard)
    if code == PASS:
        code, line = attempt(test)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # The way back runs to its end.
        ended, reason = attempt(back)
        say("end", "the controller has 2 ready pods" if ended == PASS else reason)
        if code == PASS and ended != PASS:
            code, line = ended, reason
    print(line, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
