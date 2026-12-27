"""The workspace share policies of a sandbox (tnwks-coe effort 0017, task 5.1).

kubernetes/apps/ai/agents/admission/app/workspace-share.yaml points the volume
workspace of each sandbox workload pod at the claim workspace-share, and
refuses the pod otherwise, in each namespace with the label of LABEL.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml
from test_hand_written_rules import docker

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/admission/app"
LABEL = "agents.home.arpa/workspace-share"
SELECTOR = {"matchLabels": {LABEL: "true"}}


def objects():
    return {
        (doc["kind"], doc["metadata"]["name"]): doc
        for doc in yaml.safe_load_all((APP / "workspace-share.yaml").read_text())
        if doc
    }


def test_the_app_lists_the_file():
    kustomization = yaml.safe_load((APP / "kustomization.yaml").read_text())
    assert "./workspace-share.yaml" in kustomization["resources"]


def test_the_file_has_the_two_policies_and_their_bindings():
    assert sorted(objects()) == [
        ("MutatingAdmissionPolicy", "agents-sandbox-workspace-share"),
        ("MutatingAdmissionPolicyBinding", "agents-sandbox-workspace-share"),
        ("ValidatingAdmissionPolicy", "agents-sandbox-workspace-guard"),
        ("ValidatingAdmissionPolicyBinding", "agents-sandbox-workspace-guard"),
    ]


def test_both_policies_act_on_a_pod_create_only_and_fail_closed():
    for key in [
        ("MutatingAdmissionPolicy", "agents-sandbox-workspace-share"),
        ("ValidatingAdmissionPolicy", "agents-sandbox-workspace-guard"),
    ]:
        spec = objects()[key]["spec"]
        assert spec["failurePolicy"] == "Fail", key
        assert spec["matchConstraints"]["resourceRules"] == [
            {"apiGroups": [""], "apiVersions": ["v1"], "operations": ["CREATE"], "resources": ["pods"]}
        ], key
        assert "'openshell.ai/boundary-role'] == 'workload'" in spec["matchConditions"][0]["expression"], key


def test_the_policy_sets_the_claim_and_the_guard_checks_it():
    found = objects()
    mutation = found[("MutatingAdmissionPolicy", "agents-sandbox-workspace-share")]["spec"]["mutations"]
    assert len(mutation) == 1
    assert 'claimName: "workspace-share"' in mutation[0]["applyConfiguration"]["expression"]
    validations = found[("ValidatingAdmissionPolicy", "agents-sandbox-workspace-guard")]["spec"]["validations"]
    assert len(validations) == 1
    assert "claimName == 'workspace-share'" in validations[0]["expression"]


def test_both_bindings_select_the_label_and_the_guard_denies():
    found = objects()
    for kind in ["MutatingAdmissionPolicyBinding", "ValidatingAdmissionPolicyBinding"]:
        name = next(n for k, n in found if k == kind)
        assert found[(kind, name)]["spec"]["matchResources"] == {"namespaceSelector": SELECTOR}, kind
    guard = found[("ValidatingAdmissionPolicyBinding", "agents-sandbox-workspace-guard")]["spec"]
    assert guard["validationActions"] == ["Deny"]


def test_only_agents_infra_has_the_label():
    # Task 5.1 added the policies with no namespace labeled; the PR of phase 3
    # (task 5.3) labels agents-infra. Each other agent gets it in its phase.
    hits = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "kubernetes").rglob("*.yaml")
        if path.parent != APP and LABEL in path.read_text(errors="replace")
    ]
    assert hits == ["kubernetes/apps/ai/agents/infra/namespace.yaml"]


CASES = [
    "test_a_workload_pod_gets_the_claim_workspace_share",
    "test_a_workload_pod_on_the_share_already_is_admitted",
    "test_a_workload_pod_with_an_emptydir_workspace_is_refused",
    "test_a_workload_pod_with_no_workspace_volume_passes",
    "test_a_pod_that_is_not_a_workload_pod_is_left_alone",
    "test_a_workload_pod_in_an_unlabeled_namespace_is_left_alone",
    "test_a_workload_pod_is_refused_when_the_mutation_is_gone",
    # test_household_share.py, the policies of household-share.yaml.
    "test_household_the_guard_has_no_type_warning",
    "test_household_old_image_keeps_its_own_claim",
    "test_household_old_image_is_refused_on_each_share",
    "test_household_new_image_gets_the_share_of_its_agent",
    "test_household_new_image_with_an_unknown_name_is_refused",
    "test_household_new_image_with_a_second_share_is_refused",
    "test_household_init_containers_count",
    "test_household_a_missing_workspace_volume",
    "test_household_a_workspace_that_is_not_a_claim",
    "test_household_an_image_of_another_repository_gets_no_share",
    "test_household_another_digest_of_the_sandbox_image_is_refused",
    "test_household_a_pod_that_is_not_a_workload_pod_is_left_alone",
    "test_household_policies_do_not_change_infra",
    "test_household_new_image_is_refused_when_the_mutation_is_gone",
]


def test_the_cases_on_a_throwaway_api_server():
    docker()
    env = dict(os.environ, PYTHON=sys.executable)
    env.pop("KUBECONFIG", None)
    result = subprocess.run(["bash", str(APP.parent / "tests/run.sh")], capture_output=True, text=True,
                            timeout=900, check=False, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output[-12000:]
    for case in CASES:
        assert re.search(rf"^{case} \(.*\) \.\.\. ok$", output, re.MULTILINE), (case, output[-6000:])
