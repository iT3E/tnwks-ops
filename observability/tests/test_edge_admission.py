"""The admission policies of Envoy Gateway
(kubernetes/apps/networking/envoy-gateway/admission).

The rules run on a throwaway API server in tests/run.sh, which the last test
here starts, with Docker. The other tests check what that harness can not see:
that the script is the one of the edge lab, that both sites apply the
policies, and that they refuse.
"""

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker

ROOT = Path(__file__).resolve().parents[2]
ADMISSION = ROOT / "kubernetes/apps/networking/envoy-gateway/admission"
LAB = ROOT / "kubernetes/apps/ai/agents/lab/edge-lab/app/scripts/objects.py"
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist


def policies(kind):
    docs = yaml.safe_load_all((ADMISSION / "policy.yaml").read_text(encoding="utf-8"))
    return {d["metadata"]["name"]: d["spec"] for d in docs if d["kind"] == kind}


def test_the_script_is_the_one_of_the_edge_lab():
    spec = importlib.util.spec_from_file_location("edge_lab_objects", LAB)
    lab = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lab)
    variables = policies("ValidatingAdmissionPolicy")["edge-extension-policies"]["variables"]
    (script,) = [v["expression"] for v in variables if v["name"] == "script"]
    tested = lab.LUA.lstrip("\n").replace(lab.SIGNIN, "@SIGNIN@").replace('"lab.signin"', '"edge.signin"')
    assert script == f"r'''{tested}'''"
    assert script.count("@SIGNIN@") == 1


def test_the_policies_refuse():
    found, bindings = policies("ValidatingAdmissionPolicy"), policies("ValidatingAdmissionPolicyBinding")
    assert {b["policyName"] for b in bindings.values()} == set(found)
    for spec in bindings.values():
        assert set(spec) == {"policyName", "validationActions"}
        assert spec["validationActions"] == ["Deny"]
    for spec in found.values():
        assert spec["failurePolicy"] == "Fail"
        assert "matchConditions" not in spec


@pytest.mark.parametrize("site", classlist.SITES)
def test_the_site_applies_the_policies(site):
    child = classlist.walk(site)["flux-system/envoy-gateway-admission"]
    assert child.path == ADMISSION.relative_to(ROOT).as_posix()
    assert {d["kind"] for d in child.build.docs} == {
        "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}


def test_the_rules_on_a_throwaway_api_server():
    docker()
    env = dict(os.environ, PYTHON=sys.executable)
    env.pop("KUBECONFIG", None)
    result = subprocess.run(["bash", str(ADMISSION / "tests/run.sh")], capture_output=True, text=True,
                            timeout=900, check=False, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output[-12000:]
    text = (ADMISSION / "tests/test_edge_policies.py").read_text(encoding="utf-8")
    cases = re.findall(r"^    def (test_\w+)\(", text, re.MULTILINE)
    assert "test_a_changed_script_is_refused" in cases
    for case in cases:
        assert re.search(rf"^{case} \(", output, re.MULTILINE), (case, output[-6000:])
    assert re.search(rf"^Ran {len(cases)} tests in ", output, re.MULTILINE), output[-6000:]
    assert "skipped" not in output, output[-6000:]
