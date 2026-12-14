"""The cases of the workspace share policies of a sandbox on a throwaway API server.

run.sh starts the API server and runs this file in a plain Python image, with
the policies of ../app/workspace-share.yaml as JSON (render.py). No kubelet
runs, so each pod is a dry run: it goes through admission, and the API server
returns the pod as the policies left it.
"""

import json
import ssl
import time
import unittest
import urllib.error
import urllib.request

API = "https://apiserver:6443"
ADMISSION = "/apis/admissionregistration.k8s.io/v1"
LABEL = "agents.home.arpa/workspace-share"
# agents-infra has the label of the bindings here; agents-main has not.
LABELED = "agents-infra"
UNLABELED = "agents-main"
WORKLOAD = {"openshell.ai/boundary-role": "workload"}
# The claim that OpenShell makes for the sandbox of infra.
OWN_CLAIM = "workspace-default--oc-1xq4os1q6gv2p7xa"
GUARD = "agents-sandbox-workspace-guard"
PLURAL = {
    "MutatingAdmissionPolicy": "mutatingadmissionpolicies",
    "MutatingAdmissionPolicyBinding": "mutatingadmissionpolicybindings",
    "ValidatingAdmissionPolicy": "validatingadmissionpolicies",
    "ValidatingAdmissionPolicyBinding": "validatingadmissionpolicybindings",
}
CONTEXT = ssl.create_default_context(cafile="/pki/ca.crt")
CONTEXT.load_cert_chain("/pki/admin.crt", "/pki/admin.key")

with open("/work/policies.json", encoding="utf-8") as f:
    POLICIES = json.load(f)


def call(method, path, body=None):
    """The status and the JSON body of one request."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(API + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, context=CONTEXT, timeout=30) as response:
            return response.status, parse(response.read())
    except urllib.error.HTTPError as error:
        return error.code, parse(error.read())


def parse(raw):
    try:
        return json.loads(raw or b"{}")
    except json.JSONDecodeError:
        return {"text": raw.decode(errors="replace")}


def wait_for(what, test, seconds=90):
    for _ in range(seconds):
        try:
            if test():
                return
        except OSError:
            pass
        time.sleep(1)
    raise AssertionError(f"no {what} in {seconds} s")


def claim(name, volume="workspace"):
    return {"name": volume, "persistentVolumeClaim": {"claimName": name}}


EMPTY = {"name": "workspace", "emptyDir": {}}


def pod(namespace, volumes, labels=None):
    """A dry run of a pod with these volumes and labels: the status and body."""
    mounts = [{"name": v["name"], "mountPath": "/mnt/" + v["name"]} for v in volumes]
    metadata = {"name": "probe"}
    if labels:
        metadata["labels"] = labels
    spec = {
        "containers": [{"name": "main", "image": "registry.k8s.io/pause:3.10", "volumeMounts": mounts}],
        "volumes": volumes,
    }
    body = {"apiVersion": "v1", "kind": "Pod", "metadata": metadata, "spec": spec}
    return call("POST", f"/api/v1/namespaces/{namespace}/pods?dryRun=All", body)


def volume(body, name="workspace"):
    """The volume of this name of an admitted pod."""
    (found,) = [v for v in body["spec"].get("volumes", []) if v["name"] == name]
    return found


def claim_name(body, name="workspace"):
    return volume(body, name).get("persistentVolumeClaim", {}).get("claimName")


def mutated():
    status, body = pod(LABELED, [claim(OWN_CLAIM)], WORKLOAD)
    return status == 201 and claim_name(body) == "workspace-share"


def setUpModule():
    wait_for("API server", lambda: call("GET", "/readyz")[0] == 200, 120)
    status, body = call("GET", ADMISSION)
    served = [r["name"] for r in body.get("resources", [])]
    assert "mutatingadmissionpolicies" in served, served
    for namespace, labels in [(LABELED, {LABEL: "true"}), (UNLABELED, {})]:
        doc = {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": namespace, "labels": labels}}
        status, body = call("POST", "/api/v1/namespaces", doc)
        assert status == 201, body
        # No controller makes the ServiceAccount that a pod names by default.
        call(
            "POST",
            f"/api/v1/namespaces/{namespace}/serviceaccounts",
            {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "default"}},
        )
    for doc in POLICIES:
        status, body = call("POST", f"{ADMISSION}/{PLURAL[doc['kind']]}", doc)
        assert status == 201, body
    wait_for("mutation in force", mutated)
    wait_for("guard in force", lambda: pod(LABELED, [EMPTY], WORKLOAD)[0] == 403)


class Labeled(unittest.TestCase):
    """A namespace with the label of the bindings."""

    def test_a_workload_pod_gets_the_claim_workspace_share(self):
        status, body = pod(LABELED, [claim(OWN_CLAIM), {"name": "tmp", "emptyDir": {}}], WORKLOAD)
        self.assertEqual(status, 201, body)
        self.assertEqual(claim_name(body), "workspace-share")
        self.assertNotIn("emptyDir", volume(body))
        # The policy changes that one field: the other volume stays.
        self.assertIn("emptyDir", volume(body, "tmp"))

    def test_a_workload_pod_on_the_share_already_is_admitted(self):
        status, body = pod(LABELED, [claim("workspace-share")], WORKLOAD)
        self.assertEqual(status, 201, body)
        self.assertEqual(claim_name(body), "workspace-share")

    def test_a_workload_pod_with_an_emptydir_workspace_is_refused(self):
        # The mutation matches a volume workspace that is a claim only, so it
        # leaves this pod as it is, and the guard sees the emptyDir.
        status, body = pod(LABELED, [EMPTY], WORKLOAD)
        self.assertEqual(status, 403, body)
        self.assertIn(GUARD, body.get("message", ""))

    def test_a_workload_pod_with_no_workspace_volume_passes(self):
        for volumes in ([], [{"name": "tmp", "emptyDir": {}}], [claim("data", volume="data")]):
            with self.subTest(volumes=volumes):
                status, body = pod(LABELED, volumes, WORKLOAD)
                self.assertEqual(status, 201, body)
                # The ServiceAccount admission adds the volume kube-api-access-*.
                names = [v["name"] for v in body["spec"].get("volumes", []) if not v["name"].startswith("kube-api-access-")]
                self.assertEqual(names, [v["name"] for v in volumes])
        status, body = pod(LABELED, [claim("data", volume="data")], WORKLOAD)
        self.assertEqual(claim_name(body, "data"), "data")

    def test_a_pod_that_is_not_a_workload_pod_is_left_alone(self):
        for labels in (None, {"openshell.ai/boundary-role": "supervisor"}):
            with self.subTest(labels=labels):
                status, body = pod(LABELED, [claim(OWN_CLAIM)], labels)
                self.assertEqual(status, 201, body)
                self.assertEqual(claim_name(body), OWN_CLAIM)
                status, body = pod(LABELED, [EMPTY], labels)
                self.assertEqual(status, 201, body)


class Unlabeled(unittest.TestCase):
    """A namespace without the label: neither policy acts."""

    def test_a_workload_pod_in_an_unlabeled_namespace_is_left_alone(self):
        status, body = pod(UNLABELED, [claim(OWN_CLAIM)], WORKLOAD)
        self.assertEqual(status, 201, body)
        self.assertEqual(claim_name(body), OWN_CLAIM)
        status, body = pod(UNLABELED, [EMPTY], WORKLOAD)
        self.assertEqual(status, 201, body)


class ZWithoutTheMutation(unittest.TestCase):
    """The guard alone. The loader sorts the classes by name, so this one,
    which takes the binding of the mutation away, runs last."""

    def test_a_workload_pod_is_refused_when_the_mutation_is_gone(self):
        path = f"{ADMISSION}/mutatingadmissionpolicybindings/agents-sandbox-workspace-share"
        status, binding = call("GET", path)
        self.assertEqual(status, 200, binding)
        status, body = call("DELETE", path)
        self.assertEqual(status, 200, body)
        try:
            wait_for("refusal with no mutation", lambda: pod(LABELED, [claim(OWN_CLAIM)], WORKLOAD)[0] == 403)
            status, body = pod(LABELED, [claim(OWN_CLAIM)], WORKLOAD)
            self.assertEqual(status, 403, body)
            self.assertIn(GUARD, body.get("message", ""))
        finally:
            for key in ("resourceVersion", "uid", "creationTimestamp", "generation", "managedFields"):
                binding["metadata"].pop(key, None)
            binding.pop("status", None)
            call("POST", f"{ADMISSION}/mutatingadmissionpolicybindings", binding)


if __name__ == "__main__":
    unittest.main(verbosity=2)
