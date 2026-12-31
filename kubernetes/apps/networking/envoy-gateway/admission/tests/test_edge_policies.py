"""The admission policies of Envoy Gateway, on a throwaway API server (run.sh).

Each case is a dry run, but for the two objects that the change cases start
from. No controller of Envoy Gateway runs.
"""

import json
import ssl
import time
import unittest
import urllib.error
import urllib.request

API = "https://apiserver:6443"
ADMISSION = "/apis/admissionregistration.k8s.io/v1"
CRDS = "/apis/apiextensions.k8s.io/v1/customresourcedefinitions"
OBJECTS = "/apis/gateway.envoyproxy.io/v1alpha1/namespaces/default"
PLURAL = {
    "EnvoyExtensionPolicy": "envoyextensionpolicies",
    "SecurityPolicy": "securitypolicies",
    "ValidatingAdmissionPolicy": "validatingadmissionpolicies",
    "ValidatingAdmissionPolicyBinding": "validatingadmissionpolicybindings",
}
CONTEXT = ssl.create_default_context(cafile="/pki/ca.crt")
CONTEXT.load_cert_chain("/pki/admin.crt", "/pki/admin.key")


def load(name):
    with open(f"/work/{name}.json", encoding="utf-8") as f:
        return json.load(f)


POLICIES, DOMAINS = load("policies"), load("domains")


def call(method, path, body=None, content_type="application/json"):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(API + path, data=data, method=method)
    request.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(request, context=CONTEXT, timeout=30) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        with error:
            raw = error.read()
        try:
            return error.code, json.loads(raw)
        except json.JSONDecodeError:
            return error.code, {"message": raw.decode(errors="replace")}


def wait_for(what, test, seconds=90):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if test():
                return
        except OSError:
            pass
        time.sleep(1)
    raise AssertionError(f"no {what} in {seconds} s")


def script(address=None):
    """The script of the policy, as an object has it."""
    (policy,) = [d for d in POLICIES if d["kind"] == "ValidatingAdmissionPolicy" and "variables" in d["spec"]]
    text = next(v["expression"] for v in policy["spec"]["variables"] if v["name"] == "script")
    address = address or f"https://oauth2.{DOMAINS['INTERNAL_DOMAIN']}/oauth2/start"
    return text.removeprefix("r'''").removesuffix("'''").replace("@SIGNIN@", address)


def made(kind, name="probe", **spec):
    target = {"group": "gateway.networking.k8s.io", "kind": "HTTPRoute", "name": "app"}
    return {"apiVersion": "gateway.envoyproxy.io/v1alpha1", "kind": kind,
            "metadata": {"name": name, "namespace": "default"}, "spec": {"targetRefs": [target], **spec}}


def lua(*scripts, name="probe"):
    return made("EnvoyExtensionPolicy", name, lua=[{"type": "Inline", "inline": s} for s in scripts])


def check(name="probe", **more):
    http = {"backendRefs": [{"name": "oauth2-proxy", "namespace": "auth", "port": 80}]}
    return made("SecurityPolicy", name, extAuth={"http": http, **more})


def path_of(doc):
    return f"{OBJECTS}/{PLURAL[doc['kind']]}"


def create(doc):
    return call("POST", path_of(doc) + "?dryRun=All", doc)


GOOD = script()
CHANGED = {
    "one character": GOOD.replace('"302"', '"303"'),
    "another address": script("https://other.example.test/oauth2/start"),
    "a line more": GOOD + "-- a comment\n",
    "no last newline": GOOD.removesuffix("\n"),
    "the placeholder": script("@SIGNIN@"),
    "another script": "function envoy_on_request(handle)\nend\n",
    "nothing": "",
}
WITHOUT_POLICIES = {}


def setUpModule():
    wait_for("API server", lambda: call("GET", "/api/v1/namespaces/default")[0] == 200)
    for crd in load("crds"):
        status, body = call("POST", CRDS, crd)
        assert status == 201, body
    for kind in ("EnvoyExtensionPolicy", "SecurityPolicy"):
        wait_for(kind, lambda kind=kind: call("GET", f"{OBJECTS}/{PLURAL[kind]}")[0] == 200)
    # The same objects with no policy: each one is valid for its CRD.
    for name, text in CHANGED.items():
        WITHOUT_POLICIES[name] = create(lua(text))
    WITHOUT_POLICIES["failOpen"] = create(check(failOpen=True))
    for doc in POLICIES:
        status, body = call("POST", f"{ADMISSION}/{PLURAL[doc['kind']]}", doc)
        assert status == 201, body
    # Both policies: one can be in force before the other.
    wait_for("policy of the script in force", lambda: create(lua(CHANGED["one character"]))[0] == 403)
    wait_for("policy of the check in force", lambda: create(check(failOpen=True))[0] == 403)


class Policies(unittest.TestCase):
    def refused(self, result, policy, text):
        status, body = result
        self.assertEqual(status, 403, body)
        self.assertIn(f"'{policy}'", body["message"])
        self.assertIn(text, body["message"])

    def script_refused(self, result):
        self.refused(result, "edge-extension-policies", "A Lua script must be the sign-in script")

    def admitted(self, result):
        status, body = result
        self.assertIn(status, (200, 201), body)

    def test_with_no_policy_each_changed_object_is_admitted(self):
        for name, result in WITHOUT_POLICIES.items():
            with self.subTest(name):
                self.admitted(result)

    def test_no_type_warning(self):
        for doc in POLICIES:
            if doc["kind"] != "ValidatingAdmissionPolicy":
                continue
            path = f"{ADMISSION}/{PLURAL[doc['kind']]}/{doc['metadata']['name']}"
            wait_for("type check", lambda path=path: call("GET", path)[1].get("status", {}).get("observedGeneration"))
            checked = call("GET", path)[1]["status"].get("typeChecking") or {}
            self.assertEqual(checked.get("expressionWarnings") or [], [])

    def test_the_script_is_admitted_with_both_addresses(self):
        for domain in DOMAINS.values():
            with self.subTest(domain):
                self.admitted(create(lua(script(f"https://oauth2.{domain}/oauth2/start"))))

    def test_a_changed_script_is_refused(self):
        for name, text in CHANGED.items():
            with self.subTest(name):
                self.script_refused(create(lua(text)))

    def test_a_changed_script_beside_the_good_one_is_refused(self):
        self.script_refused(create(lua(GOOD, CHANGED["one character"])))

    def test_a_script_of_a_configmap_is_refused(self):
        source = {"group": "", "kind": "ConfigMap", "name": "script"}
        self.script_refused(create(made("EnvoyExtensionPolicy", lua=[{"type": "ValueRef", "valueRef": source}])))

    def test_a_change_of_a_live_script_is_refused(self):
        doc = lua(GOOD, name="live")
        status, live = call("POST", path_of(doc), doc)
        self.assertEqual(status, 201, live)
        path = path_of(doc) + "/live?dryRun=All"
        self.admitted(call("PUT", path, live))
        spec = {"spec": lua(CHANGED["one character"])["spec"]}
        self.script_refused(call("PUT", path, live | spec))
        self.script_refused(call("PATCH", path, spec, "application/merge-patch+json"))

    def test_a_policy_with_no_script_is_admitted(self):
        self.admitted(create(made("EnvoyExtensionPolicy")))

    def test_an_extension_that_fails_open_is_refused(self):
        for kind in ("extProc", "wasm"):
            with self.subTest(kind):
                self.refused(create(made("EnvoyExtensionPolicy", **{kind: [{}, {"failOpen": True}]})),
                             "edge-extension-policies", "failOpen must not be true")
                self.admitted(create(made("EnvoyExtensionPolicy", **{kind: [{}, {"failOpen": False}]})))

    def test_a_check_that_fails_open_is_refused(self):
        self.refused(create(check(failOpen=True)), "edge-security-policies", "failOpen must not be true")

    def test_each_other_rule_is_admitted(self):
        self.admitted(create(check(failOpen=False)))
        self.admitted(create(check()))
        for action in ("Allow", "Deny"):
            self.admitted(create(made("SecurityPolicy", authorization={"defaultAction": action})))

    def test_a_live_check_can_not_change_to_fail_open(self):
        doc = check(name="live", failOpen=False)
        status, live = call("POST", path_of(doc), doc)
        self.assertEqual(status, 201, live)
        patch = {"spec": {"extAuth": {"failOpen": True}}}
        self.refused(call("PATCH", path_of(doc) + "/live?dryRun=All", patch, "application/merge-patch+json"),
                     "edge-security-policies", "failOpen must not be true")


if __name__ == "__main__":
    unittest.main(verbosity=2)
