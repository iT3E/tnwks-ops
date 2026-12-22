"""The policy infra-flux-mcp-fields (../app/infra-flux-mcp.yaml) on the
throwaway API server of run.sh, which runs this file after
test_flux_admission.py.

1. The type check of the API server gives no warning.
2. Each patch that the write tools of the Flux MCP server send passes, for
   the account of each site.
3. Each other change is refused, by the rule that names it.
4. Each rule switched off in turn: its own cases pass, so each can fail.
5. Another user changes the same fields: the policy does not match it.
6. The one annotation of a DaemonSet that may change is not the client's.

Both accounts are bound to cluster-admin here, so that the policy, not RBAC,
is what refuses a patch. Each case is a dry run.
"""

import copy
import unittest

import test_flux_admission as base

POLICY = base.read("infra_flux_policy")
NAME = "infra-flux-mcp-fields"
RULES = ("metadata", "annotations", "flux-spec", "workload-spec")
USERS = ("system:serviceaccount:agents-infra:flux-mcp", "system:serviceaccount:agents-infra:flux-mcp-site2")
MERGE = "application/merge-patch+json"
STRATEGIC = "application/strategic-merge-patch+json"
NAMESPACE = "tools"
REQUESTED = "reconcile.fluxcd.io/requestedAt"
FORCE = "reconcile.fluxcd.io/forceAt"
RESTARTED = "kubectl.kubernetes.io/restartedAt"

FLUX = {
    "Kustomization": {"interval": "10m", "path": "./a", "prune": True,
                      "sourceRef": {"kind": "GitRepository", "name": "s"}},
    "HelmRelease": {"interval": "10m", "chartRef": {"kind": "OCIRepository", "name": "s"},
                    "values": {"replicas": 1, "list": [1, {"a": "b"}]}},
    "GitRepository": {"interval": "10m", "url": "https://example.test/r.git", "ref": {"branch": "main"}},
    "HelmRepository": {"interval": "10m", "url": "https://example.test/charts"},
    "OCIRepository": {"interval": "10m", "url": "oci://example.test/r"},
    "HelmChart": {"interval": "10m", "chart": "c", "sourceRef": {"kind": "HelmRepository", "name": "s"}},
}
# A change of the spec of each Flux kind that no tool makes.
FLUX_CHANGES = {
    "Kustomization": {"path": "./b"},
    "HelmRelease": {"values": {"list": [1, {"a": "c"}]}},
    "GitRepository": {"url": "https://example.test/other.git"},
    "HelmRepository": {"url": "https://example.test/other"},
    "OCIRepository": {"url": "oci://example.test/other"},
    "HelmChart": {"chart": "other"},
}
WORKLOADS = ("Deployment", "StatefulSet", "DaemonSet")


def objects():
    """Two objects of each kind: full has labels, annotations and a
    finalizer; bare has none of them, and a bare Flux object is suspended."""
    out = []
    for kind, spec in FLUX.items():
        out.append((kind, "full", spec))
        out.append((kind, "bare", {**spec, "suspend": True}))
    for kind in WORKLOADS:
        for name in ("full", "bare"):
            meta = {"labels": {"app": name, "tier": "a"}}
            if name == "full":
                meta["annotations"] = {"note": "keep"}
            spec = {"selector": {"matchLabels": {"app": name}},
                    "template": {"metadata": meta, "spec": {"containers": [{"name": "c", "image": "example.test/a:1"}]}}}
            if kind != "DaemonSet":
                spec["replicas"] = 1
            if kind == "StatefulSet":
                spec["serviceName"] = "s"
            out.append((kind, name, spec))
    docs = []
    for kind, name, spec in out:
        meta = {"name": name, "namespace": NAMESPACE}
        if name == "full":
            meta |= {"labels": {"team": "a"}, "annotations": {"note": "keep"}, "finalizers": ["example.test/keep"]}
        docs.append({"apiVersion": base.VERSIONS[kind], "kind": kind, "metadata": meta, "spec": copy.deepcopy(spec)})
    return docs


def pod(meta=None, **spec):
    """A patch of the pod template of a workload."""
    template = {}
    if meta:
        template["metadata"] = meta
    if spec:
        template["spec"] = spec
    return {"spec": {"template": template}}


def allowed():
    cases = []
    for kind in FLUX:
        for name in ("full", "bare"):
            cases.append((f"reconcile a {name} {kind}", kind, name, {"metadata": {"annotations": {REQUESTED: "2"}}}, MERGE))
        cases.append((f"suspend a {kind}", kind, "full", {"spec": {"suspend": True}}, MERGE))
        cases.append((f"resume a {kind}", kind, "bare", {"spec": {"suspend": None}}, MERGE))
    cases.append(("force a HelmRelease", "HelmRelease", "full",
                  {"metadata": {"annotations": {REQUESTED: "2", FORCE: "2"}}}, MERGE))
    for kind in WORKLOADS:
        for name in ("full", "bare"):
            for content in (MERGE, STRATEGIC):
                cases.append((f"restart a {name} {kind}, {content}", kind, name,
                              pod({"annotations": {RESTARTED: "2026-12-22T10:00:00Z"}}), content))
    return cases


def denied():
    image = [{"name": "c", "image": "example.test/other:1"}]
    owner = [{"apiVersion": "v1", "kind": "ConfigMap", "name": "x", "uid": "00000000-0000-0000-0000-000000000001"}]
    cases = []
    for kind in ("Kustomization", "Deployment"):
        cases += [
            ("metadata", "add a label", kind, "bare", {"metadata": {"labels": {"x": "y"}}}),
            ("metadata", "change a label", kind, "full", {"metadata": {"labels": {"team": "b"}}}),
            ("metadata", "remove the finalizers", kind, "full", {"metadata": {"finalizers": None}}),
            ("metadata", "add an owner", kind, "full", {"metadata": {"ownerReferences": owner}}),
            ("annotations", "change an annotation", kind, "full", {"metadata": {"annotations": {"note": "x"}}}),
            ("annotations", "remove an annotation", kind, "full", {"metadata": {"annotations": {"note": None}}}),
            ("annotations", "stop the apply of Flux", kind, "bare",
             {"metadata": {"annotations": {"kustomize.toolkit.fluxcd.io/reconcile": "disabled"}}}),
        ]
    cases.append(("annotations", "a reconcile request on a workload", "Deployment", "full",
                  {"metadata": {"annotations": {REQUESTED: "2"}}}))
    for kind, change in FLUX_CHANGES.items():
        cases.append(("flux-spec", "change the spec", kind, "full", {"spec": change}))
        cases.append(("flux-spec", "change the spec with a suspend", kind, "full", {"spec": {**change, "suspend": True}}))
    cases += [
        ("flux-spec", "add a field", "Kustomization", "full", {"spec": {"force": True}}),
        ("flux-spec", "remove a field", "GitRepository", "full", {"spec": {"ref": None}}),
    ]
    for kind in WORKLOADS:
        cases += [
            ("workload-spec", "change the image", kind, "full", pod(containers=image)),
            ("workload-spec", "change the image with a restart", kind, "full",
             pod({"annotations": {RESTARTED: "x"}}, containers=image)),
            ("workload-spec", "change the account", kind, "full", pod(serviceAccountName="other")),
            ("workload-spec", "add a pod label", kind, "full", pod({"labels": {"x": "y"}})),
            ("workload-spec", "remove a pod label", kind, "full", pod({"labels": {"tier": None}})),
            ("workload-spec", "add a pod annotation", kind, "bare", pod({"annotations": {"x": "y"}})),
            ("workload-spec", "remove a pod annotation", kind, "full", pod({"annotations": {"note": None}})),
        ]
    cases += [("workload-spec", "scale", kind, "full", {"spec": {"replicas": 0}}) for kind in ("Deployment", "StatefulSet")]
    return cases


def patch(kind, name, body, user, content=MERGE):
    path = base.collection({"apiVersion": base.VERSIONS[kind], "kind": kind, "metadata": {"namespace": NAMESPACE}})
    status, answer, _ = base.call("PATCH", f"{path}/{name}?dryRun=All", body, user, content)
    return status, answer.get("message", "")


def apply_policy(drop=None):
    for doc in copy.deepcopy(POLICY):
        if drop and doc["kind"] == "ValidatingAdmissionPolicy":
            left = [v for v in doc["spec"]["validations"] if f"{NAME}/{drop}: " not in v["messageExpression"]]
            assert len(left) == len(doc["spec"]["validations"]) - 1, drop
            doc["spec"]["validations"] = left
        plural = base.KINDS[doc["kind"]][0]
        status, body, _ = base.call("PATCH", f"{base.ADMISSION}/{plural}/{NAME}?fieldManager=test&force=true",
                                    doc, content_type="application/apply-patch+yaml")
        assert status in (200, 201), (doc["kind"], status, body.get("message"))


def refused(case, user=USERS[0]):
    rule, _, kind, name, body = case
    status, message = patch(kind, name, body, user)
    return status == 403 and f"{NAME}/{rule}: " in message


class InfraFluxMcp(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        for crd in base.CRDS:
            status, _, _ = base.create(crd, dry=False)
            assert status in (201, 409), (crd["metadata"]["name"], status)
        status, _, _ = base.create(base.obj("Namespace", NAMESPACE), dry=False)
        assert status in (201, 409), status
        for user in USERS:
            status, _, _ = base.create(base.obj("ClusterRoleBinding", "infra-" + user.rsplit(":", 1)[1],
                roleRef={"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "cluster-admin"},
                subjects=[{"apiGroup": "rbac.authorization.k8s.io", "kind": "User", "name": user}]), dry=False)
            assert status in (201, 409), (user, status)
        for doc in objects():
            base.wait_for(f"a {doc['kind']}", lambda d=doc: base.create(d, dry=False)[0] in (201, 409), 30)
        apply_policy()
        base.wait_for("the policy in force", lambda: refused(denied()[0]), 30)

    def test_1_type_check(self):
        path = f"{base.ADMISSION}/validatingadmissionpolicies/{NAME}"
        base.wait_for("a type check", lambda: "typeChecking" in base.call("GET", path)[1].get("status", {}))
        self.assertEqual(base.call("GET", path)[1]["status"]["typeChecking"].get("expressionWarnings", []), [])

    def test_2_the_patches_of_the_tools_pass(self):
        for user in USERS:
            wrong = [(what, *result) for what, kind, name, body, content in allowed()
                     if (result := patch(kind, name, body, user, content))[0] != 200]
            self.assertEqual(wrong, [], user)

    def test_3_each_other_change_is_refused(self):
        self.assertEqual({c[0] for c in denied()}, set(RULES))
        for user in USERS:
            wrong = [(c[:4], patch(*c[2:5], user)) for c in denied() if not refused(c, user)]
            self.assertEqual(wrong, [], user)

    def test_4_each_rule_can_fail(self):
        try:
            for rule in RULES:
                own = [c for c in denied() if c[0] == rule]
                apply_policy(drop=rule)
                base.wait_for(f"{rule} off", lambda c=own[0]: patch(*c[2:5], USERS[0])[0] == 200, 30)
                wrong = [(c[:4], patch(*c[2:5], USERS[0])) for c in own if patch(*c[2:5], USERS[0])[0] != 200]
                self.assertEqual(wrong, [], rule)
        finally:
            apply_policy()

    def test_5_another_user_is_not_matched(self):
        wrong = [(c[:4], patch(*c[2:5], None)) for c in denied() if patch(*c[2:5], None)[0] != 200]
        self.assertEqual(wrong, [])

    def test_6_the_generation_of_a_daemonset_is_the_api_servers(self):
        # The policy lets this annotation change, as a restart changes it.
        # The API server drops a value that a client sends.
        key = "deprecated.daemonset.template.generation"
        path = base.collection({"apiVersion": "apps/v1", "kind": "DaemonSet", "metadata": {"namespace": NAMESPACE}})
        before = base.call("GET", f"{path}/full")[1]["metadata"]["annotations"][key]
        status, body, _ = base.call("PATCH", f"{path}/full?dryRun=All", {"metadata": {"annotations": {key: "99"}}},
                                    USERS[0], MERGE)
        self.assertEqual((status, body["metadata"]["annotations"][key]), (200, before), body.get("message"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
