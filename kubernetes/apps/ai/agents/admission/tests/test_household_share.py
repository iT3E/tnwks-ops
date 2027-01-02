"""The cases of the household share policies on a throwaway API server.

run.sh runs this file after test_workspace_share.py, on the same API server,
so the policies of infra are in force too. The pods have the form that
OpenShell v0.1.10 gives a workload pod: one container and two init
containers, of which workspace-init mounts the workspace.
"""

import json
import unittest

import test_workspace_share as base
from test_workspace_share import (
    ADMISSION,
    EMPTY,
    PLURAL,
    WORKLOAD,
    call,
    claim,
    claim_name,
    volume,
    wait_for,
)

HOUSEHOLD = "agents-household"
GUARD = "agents-household-workspace-guard"
OLD = "docker.io/library/python:3.13-slim@sha256:" + "e" * 64
# The digest of the policy (observability/tests/test_household_shares.py).
DIGEST = "@sha256:260f72bb4d05ff72dfbf5e4187ed9d584555482f446f56ea184389ddc2a3017f"
NEW = "ghcr.io/it3e/tnwks-sandbox-image:0.1.0" + DIGEST
BOOTSTRAP = "quay.io/ai-openshell/sandbox:0.1.10"
AGENTS = {
    "default--oc-1mby7fbturlgxujj": "workspace-share-coordinator",
    "default--oc-5acepqz0eukpja2x": "workspace-share-finance",
    "default--oc-25avgnm0dieobjqf": "workspace-share-health",
}
COORDINATOR = "default--oc-1mby7fbturlgxujj"
UNKNOWN = "default--oc-aaaaaaaaaaaaaaaa"
TMP = {"name": "openshell-run", "emptyDir": {}}

with open("/work/household.json", encoding="utf-8") as f:
    POLICIES = json.load(f)


def own(name):
    """The claim that OpenShell makes for a sandbox."""
    return "workspace-" + name


def sandbox(name, image, volumes=None, namespace=HOUSEHOLD, init=None, labels=WORKLOAD):
    """A dry run of a pod in the form of OpenShell: the status and the body."""
    volumes = [claim(own(name)), TMP] if volumes is None else volumes
    mounts = [{"name": v["name"], "mountPath": "/mnt/" + v["name"]} for v in volumes]
    workspace = [m for m in mounts if m["name"] == "workspace"]
    spec = {
        "containers": [{"name": "agent", "image": image, "volumeMounts": mounts}],
        "initContainers": [
            {"name": "openshell-sandbox-bootstrap", "image": BOOTSTRAP},
            {"name": "workspace-init", "image": init or image, "volumeMounts": workspace},
        ],
        "volumes": volumes,
    }
    body = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "labels": labels}, "spec": spec}
    return call("POST", f"/api/v1/namespaces/{namespace}/pods?dryRun=All", body)


def admitted_claim(name):
    """The claim of an admitted pod, None for a refusal. One request gives both
    the status and the body: while the API server loads the policies, the next
    request can get another answer."""
    status, body = sandbox(name, NEW)
    return claim_name(body) if status == 201 else None


def setUpModule():
    wait_for("API server", lambda: call("GET", "/readyz")[0] == 200, 120)
    status, body = call("POST", "/api/v1/namespaces", {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": HOUSEHOLD}})
    assert status == 201, body
    call("POST", f"/api/v1/namespaces/{HOUSEHOLD}/serviceaccounts",
         {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "default"}})
    for doc in POLICIES:
        status, body = call("POST", f"{ADMISSION}/{PLURAL[doc['kind']]}", doc)
        assert status == 201, body
    wait_for("mutation in force", lambda: admitted_claim(COORDINATOR) == AGENTS[COORDINATOR])
    wait_for("guard in force", lambda: sandbox(UNKNOWN, NEW)[0] == 403)


class Household(unittest.TestCase):
    def refused(self, result):
        status, body = result
        self.assertEqual(status, 403, body)
        self.assertIn(GUARD, body.get("message", ""))

    def kept(self, result, name):
        status, body = result
        self.assertEqual(status, 201, body)
        self.assertEqual(claim_name(body), own(name))

    def test_household_the_guard_has_no_type_warning(self):
        path = f"{ADMISSION}/validatingadmissionpolicies/{GUARD}"

        def checked():
            body = call("GET", path)[1]
            return body.get("status", {}).get("observedGeneration") == body["metadata"]["generation"]

        wait_for("type check", checked)
        found = call("GET", path)[1]["status"].get("typeChecking", {}).get("expressionWarnings", [])
        self.assertEqual(found, [])

    def test_household_old_image_keeps_its_own_claim(self):
        for name in [*AGENTS, UNKNOWN]:
            with self.subTest(name=name):
                self.kept(sandbox(name, OLD), name)

    def test_household_old_image_is_refused_on_each_share(self):
        shares = [c + s for c in AGENTS.values() for s in ("", "-ro")] + ["vault-rw", "vault-ro"]
        for name in [*AGENTS, UNKNOWN]:
            for share in shares:
                with self.subTest(name=name, share=share):
                    self.refused(sandbox(name, OLD, [claim(share)]))
                    self.refused(sandbox(name, OLD, [claim(own(name)), claim(share, volume="data")]))

    def test_household_new_image_gets_the_share_of_its_agent(self):
        for name, share in AGENTS.items():
            for image in (NEW, "ghcr.io/it3e/tnwks-sandbox-image" + DIGEST):
                with self.subTest(name=name, image=image):
                    status, body = sandbox(name, image)
                    self.assertEqual(status, 201, body)
                    self.assertEqual(claim_name(body), share)
                    self.assertIn("emptyDir", volume(body, "openshell-run"))

    def test_household_new_image_with_an_unknown_name_is_refused(self):
        self.refused(sandbox(UNKNOWN, NEW))
        self.refused(sandbox(UNKNOWN, NEW, [claim("workspace-share-health")]))

    def test_household_new_image_with_a_second_share_is_refused(self):
        for other in ("workspace-share-finance", "workspace-share-finance-ro", "vault-rw"):
            with self.subTest(other=other):
                self.refused(sandbox(COORDINATOR, NEW, [claim(own(COORDINATOR)), claim(other, volume="data")]))

    def test_household_init_containers_count(self):
        for name in AGENTS:
            with self.subTest(name=name):
                self.refused(sandbox(name, NEW, init=OLD))
                self.refused(sandbox(name, OLD, init=NEW))

    def test_household_a_missing_workspace_volume(self):
        for name in AGENTS:
            with self.subTest(name=name):
                self.assertEqual(sandbox(name, OLD, [TMP])[0], 201)
                self.assertEqual(sandbox(name, OLD, [])[0], 201)
                self.refused(sandbox(name, NEW, [TMP]))
                self.refused(sandbox(name, NEW, []))

    def test_household_a_workspace_that_is_not_a_claim(self):
        self.assertEqual(sandbox(COORDINATOR, OLD, [EMPTY])[0], 201)
        self.refused(sandbox(COORDINATOR, NEW, [EMPTY]))

    def test_household_an_image_of_another_repository_gets_no_share(self):
        for image in ("ghcr.io/it3e/tnwks-sandbox-image-x" + DIGEST, "example.org/ghcr.io/it3e/tnwks-sandbox-image" + DIGEST,
                      "ghcrxio/it3e/tnwks-sandbox-image" + DIGEST, "docker.io/library/python" + DIGEST):
            with self.subTest(image=image):
                self.kept(sandbox(COORDINATOR, image), COORDINATOR)
                self.refused(sandbox(COORDINATOR, image, [claim(AGENTS[COORDINATOR])]))
                self.refused(sandbox(COORDINATOR, image, [claim(own(COORDINATOR)), claim(AGENTS[COORDINATOR] + "-ro", volume="x")]))

    def test_household_another_digest_of_the_sandbox_image_is_refused(self):
        repository = "ghcr.io/it3e/tnwks-sandbox-image"
        for image in (repository + "@sha256:" + "3" * 64, repository + ":0.1.0@sha256:" + "3" * 64, repository + ":0.1.0",
                      repository, NEW + "0"):
            for name in [*AGENTS, UNKNOWN]:
                with self.subTest(name=name, image=image):
                    self.refused(sandbox(name, image))
                    self.refused(sandbox(name, image, [claim("workspace-share-health")]))
            with self.subTest(init=image):
                self.refused(sandbox(COORDINATOR, NEW, init=image))
                self.refused(sandbox(COORDINATOR, OLD, init=image))

    def test_household_a_pod_that_is_not_a_workload_pod_is_left_alone(self):
        for labels in ({}, {"openshell.ai/boundary-role": "supervisor"}):
            with self.subTest(labels=labels):
                self.kept(sandbox(UNKNOWN, NEW, labels=labels), UNKNOWN)

    def test_household_policies_do_not_change_infra(self):
        name = "default--oc-1xq4os1q6gv2p7xa"
        for pod_name in (name, *AGENTS):
            for image in (OLD, NEW):
                with self.subTest(name=pod_name, image=image):
                    status, body = sandbox(pod_name, image, namespace=base.LABELED)
                    self.assertEqual(status, 201, body)
                    self.assertEqual(claim_name(body), "workspace-share")
        status, body = sandbox(name, NEW, [TMP], namespace=base.LABELED)
        self.assertEqual(status, 201, body)
        self.kept(sandbox(COORDINATOR, NEW, namespace=base.UNLABELED), COORDINATOR)


class ZWithoutTheMutation(unittest.TestCase):
    """The guard alone. This class runs last: it takes the binding of the
    mutation away."""

    def test_household_new_image_is_refused_when_the_mutation_is_gone(self):
        path = f"{ADMISSION}/mutatingadmissionpolicybindings/agents-household-workspace-share"
        self.assertEqual(call("DELETE", path)[0], 200)
        wait_for("refusal with no mutation", lambda: sandbox(COORDINATOR, NEW)[0] == 403)
        for name in AGENTS:
            with self.subTest(name=name):
                status, body = sandbox(name, NEW)
                self.assertEqual(status, 403, body)
                self.assertIn(GUARD, body.get("message", ""))
                status, body = sandbox(name, OLD)
                self.assertEqual(status, 201, body)
                self.assertEqual(claim_name(body), own(name))


if __name__ == "__main__":
    unittest.main(verbosity=2)
