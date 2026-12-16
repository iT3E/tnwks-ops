"""Tests for bin/terraform-state-compare, the state compare of effort 0018
(task 2.11): sample states in format version 4, with example values only.

    python3 -m unittest discover -s .github/scripts -p test_terraform_state_compare.py -v
"""
from __future__ import annotations

import base64
import contextlib
import copy
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("state_compare", str(ROOT / "bin/terraform-state-compare"))
spec = importlib.util.spec_from_loader("state_compare", loader)
sc = importlib.util.module_from_spec(spec)
sys.modules["state_compare"] = sc
loader.exec_module(sc)

# Example values that must never reach the output.
HIDDEN_A = "example-hidden-value-1"
HIDDEN_B = "example-hidden-value-2"
PRIVATE = base64.b64encode(b'{"example-private-field":"example-private-data"}').decode()
RESULT = "example-random-result"
OUTPUT = "example-output-value"
VALUES = (HIDDEN_A, HIDDEN_B, PRIVATE, RESULT, OUTPUT, "example-key-id", "example-check-id")


def base_state():
    return {
        "version": 4,
        "terraform_version": "1.11.4",
        "serial": 41,
        "lineage": "example-lineage",
        "outputs": {
            "smtp_login": {"value": OUTPUT, "type": "string", "sensitive": True},
            "region": {"value": "example-region", "type": "string"},
        },
        "resources": [
            {
                "module": "module.aws",
                "mode": "managed",
                "type": "aws_iam_access_key",
                "name": "smtp_user",
                "provider": 'provider["registry.terraform.io/hashicorp/aws"]',
                "instances": [{
                    "schema_version": 0,
                    "attributes": {"id": "example-key-id", "hidden": HIDDEN_A, "status": "Active"},
                    "sensitive_attributes": [[{"type": "get_attr", "value": "hidden"}]],
                    "private": PRIVATE,
                    "dependencies": ["module.aws.aws_iam_user.smtp_user"],
                }],
            },
            {
                "module": "module.aws",
                "mode": "managed",
                "type": "random_password",
                "name": "app",
                "provider": 'provider["registry.terraform.io/hashicorp/random"]',
                "instances": [{"schema_version": 3, "attributes": {"result": RESULT, "length": 32}}],
            },
            {
                "module": "module.healthchecks",
                "mode": "managed",
                "type": "healthchecksio_check",
                "name": "this",
                "each": "map",
                "provider": 'provider["registry.terraform.io/kristofferahl/healthchecksio"]',
                "instances": [
                    {"index_key": "homelab", "schema_version": 0, "attributes": {"id": "example-check-id"}},
                    {"index_key": "other", "schema_version": 0, "attributes": {"id": "example-check-id-2"}},
                ],
            },
            {
                "mode": "managed",
                "type": "terraform_data",
                "name": "marker",
                "each": "list",
                "provider": 'provider["terraform.io/builtin/terraform"]',
                "instances": [{"index_key": 0, "schema_version": 0, "attributes": {"input": HIDDEN_B}}],
            },
            {
                "mode": "data",
                "type": "aws_caller_identity",
                "name": "current",
                "provider": 'provider["registry.terraform.io/hashicorp/aws"]',
                "instances": [{"schema_version": 0, "attributes": {"id": "example-caller"}}],
            },
        ],
        "check_results": None,
    }


KEY = "module.aws.aws_iam_access_key.smtp_user"


def instance(state, address):
    for r in state["resources"]:
        for i in r["instances"]:
            if sc.instance_address(r, i) == address:
                return i
    raise KeyError(address)


def run(old, new, *extra):
    """Runs main() as the CLI does; returns (exit code, stdout, stderr)."""
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for n, doc in enumerate((old, new)):
            p = Path(d) / f"v{n}.tfstate"
            p.write_text(doc if isinstance(doc, str) else json.dumps(doc))
            paths.append(str(p))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sc.main([*extra, *paths])
    return code, out.getvalue(), err.getvalue()


def changed(edit):
    new = base_state()
    edit(new)
    return new


class Equal(unittest.TestCase):
    def test_same_state_is_equal(self):
        code, out, err = run(base_state(), base_state())
        self.assertEqual(code, 0, out + err)
        self.assertIn("are equal.", out)
        self.assertIn("Instances: 6 in old, 6 in new; 0 added, 0 removed, 0 differ, 6 equal.", out)
        self.assertIn("Outputs: 2 in old, 2 in new; 0 added, 0 removed, 0 differ, 2 equal.", out)
        self.assertNotIn("Differ:", out)

    def test_serial_is_not_counted(self):
        code, out, _ = run(base_state(), changed(lambda s: s.update(serial=42)))
        self.assertEqual(code, 0, out)
        self.assertIn("serial differ (not counted)", out)

    def test_order_of_resources_and_keys_does_not_matter(self):
        new = base_state()
        new["resources"].reverse()
        new["resources"][0] = dict(reversed(list(new["resources"][0].items())))
        self.assertEqual(run(base_state(), new)[0], 0)


class Differ(unittest.TestCase):
    def assert_only(self, new, address, field):
        code, out, _ = run(base_state(), new)
        self.assertEqual(code, 1, out)
        self.assertIn(f"Differ: {address}\n  {field}: differ\n", out)
        self.assertIn("1 differ, 5 equal.", out)
        block = out.split(f"Differ: {address}\n", 1)[1].split("\n")
        self.assertEqual([line for line in block if line.startswith("  ")], [f"  {field}: differ"])

    def test_sensitive_attribute(self):
        self.assert_only(changed(lambda s: instance(s, KEY)["attributes"].update(hidden=HIDDEN_B)),
                         KEY, "attribute hidden")

    def test_value_only_in_the_state(self):
        self.assert_only(changed(lambda s: instance(s, "module.aws.random_password.app")["attributes"].update(result="example-other")),
                         "module.aws.random_password.app", "attribute result")

    def test_sensitive_attributes(self):
        self.assert_only(changed(lambda s: instance(s, KEY).update(sensitive_attributes=[])), KEY, "sensitive_attributes")

    def test_private(self):
        self.assert_only(changed(lambda s: instance(s, KEY).update(private=base64.b64encode(b"example-other").decode())),
                         KEY, "private")

    def test_schema_version(self):
        self.assert_only(changed(lambda s: instance(s, KEY).update(schema_version=1)), KEY, "schema_version")

    def test_dependencies(self):
        self.assert_only(changed(lambda s: instance(s, KEY).update(dependencies=[])), KEY, "dependencies")

    def test_other_instance_fields(self):
        self.assert_only(changed(lambda s: s["resources"][1]["instances"][0].update(schema_version=4)),
                         "module.aws.random_password.app", "schema_version")
        code, out, _ = run(base_state(), changed(lambda s: instance(s, KEY).update(create_before_destroy=True)))
        self.assertEqual(code, 1)
        self.assertIn(f"Differ: {KEY}\n  create_before_destroy: differ (only in new)\n", out)

    def test_provider_of_the_resource(self):
        def edit(s):
            s["resources"][1]["provider"] = 'provider["registry.terraform.io/hashicorp/random"].other'
        self.assert_only(changed(edit), "module.aws.random_password.app", "resource provider")

    def test_index_keys_and_data_sources(self):
        self.assert_only(changed(lambda s: instance(s, 'module.healthchecks.healthchecksio_check.this["other"]')["attributes"].update(id="example-x")),
                         'module.healthchecks.healthchecksio_check.this["other"]', "attribute id")
        self.assert_only(changed(lambda s: instance(s, "terraform_data.marker[0]")["attributes"].update(input="example-x")),
                         "terraform_data.marker[0]", "attribute input")
        self.assert_only(changed(lambda s: instance(s, "data.aws_caller_identity.current")["attributes"].update(id="example-x")),
                         "data.aws_caller_identity.current", "attribute id")

    def test_attribute_only_in_one(self):
        code, out, _ = run(base_state(), changed(lambda s: instance(s, KEY)["attributes"].pop("status")))
        self.assertEqual(code, 1)
        self.assertIn("  attribute status: differ (only in old)", out)
        code, out, _ = run(base_state(), changed(lambda s: instance(s, KEY)["attributes"].update(extra=HIDDEN_A)))
        self.assertIn("  attribute extra: differ (only in new)", out)

    def test_added_and_removed_instances(self):
        def edit(s):
            s["resources"][2]["instances"].pop(1)
            s["resources"][2]["instances"].append({"index_key": "added", "schema_version": 0, "attributes": {"id": "example-y"}})
        code, out, _ = run(base_state(), changed(edit))
        self.assertEqual(code, 1)
        self.assertIn('Added: module.healthchecks.healthchecksio_check.this["added"]', out)
        self.assertIn('Removed: module.healthchecks.healthchecksio_check.this["other"]', out)
        self.assertIn("1 added, 1 removed, 0 differ, 5 equal.", out)

    def test_deposed_instance_is_its_own_address(self):
        def edit(s):
            dep = copy.deepcopy(instance(s, KEY))
            dep["deposed"] = "example0"
            s["resources"][0]["instances"].append(dep)
        code, out, _ = run(base_state(), changed(edit))
        self.assertEqual(code, 1)
        self.assertIn(f"Added: {KEY} (deposed example0)", out)

    def test_outputs(self):
        code, out, _ = run(base_state(), changed(lambda s: s["outputs"]["smtp_login"].update(value=HIDDEN_A)))
        self.assertEqual(code, 1)
        self.assertIn("Differ: output smtp_login\n  value: differ\n", out)
        code, out, _ = run(base_state(), changed(lambda s: s["outputs"]["region"].update(sensitive=True)))
        self.assertIn("Differ: output region\n  sensitive: differ (only in new)\n", out)
        code, out, _ = run(base_state(), changed(lambda s: s["outputs"].pop("region")))
        self.assertIn("Removed: output region", out)

    def test_lineage_and_terraform_version_count(self):
        code, out, _ = run(base_state(), changed(lambda s: s.update(lineage="example-other-lineage")))
        self.assertEqual(code, 1)
        self.assertIn("lineage differ,", out)
        code, out, _ = run(base_state(), changed(lambda s: s.update(terraform_version="1.17.1")))
        self.assertEqual(code, 1)
        self.assertIn("terraform_version differ", out)

    def test_all_prints_equal_fields(self):
        code, out, _ = run(base_state(), changed(lambda s: instance(s, KEY)["attributes"].update(hidden=HIDDEN_B)), "--all")
        self.assertEqual(code, 1)
        self.assertIn("  attribute id: equal", out)
        self.assertIn("Equal: module.aws.random_password.app\n", out)
        self.assertIn("  attribute result: equal", out)
        self.assertIn("Equal: output smtp_login\n  sensitive: equal\n  type: equal\n  value: equal", out)


class Errors(unittest.TestCase):
    def test_not_json(self):
        code, out, err = run('{"hidden": "' + HIDDEN_A + '"', base_state())
        self.assertEqual(code, 2)
        self.assertIn("not readable JSON", err)

    def test_not_format_4(self):
        self.assertEqual(run({"version": 3, "modules": []}, base_state())[0], 2)
        self.assertEqual(run([], base_state())[0], 2)

    def test_bad_shapes(self):
        for edit in (lambda s: s.update(resources={}), lambda s: s.update(outputs=[]),
                     lambda s: s["resources"][0].update(instances={}),
                     lambda s: s["resources"][0].pop("type"),
                     lambda s: instance(s, KEY).update(attributes=[HIDDEN_A]),
                     lambda s: s["outputs"].update(bad=HIDDEN_A)):
            code, out, err = run(base_state(), changed(edit))
            self.assertEqual(code, 2, err)
            self.assertNotIn(HIDDEN_A, err)

    def test_duplicate_address(self):
        def edit(s):
            s["resources"].append(copy.deepcopy(s["resources"][1]))
        code, _, err = run(base_state(), changed(edit))
        self.assertEqual(code, 2)
        self.assertIn("in the state twice", err)

    def test_missing_file(self):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sc.main([str(Path(d) / "a.tfstate"), str(Path(d) / "b.tfstate")])
        self.assertEqual(code, 2)


class NoValues(unittest.TestCase):
    def forbidden(self):
        """Each example value, and each hash the script could make of one."""
        out = set(VALUES)
        for state in (base_state(),):
            for r in state["resources"]:
                for i in r["instances"]:
                    for v in list(i.get("attributes", {}).values()) + [i.get("private"), i.get("sensitive_attributes")]:
                        out.add(sc.digest(v).hex())
                        out.add(hashlib.sha256(json.dumps(v).encode()).hexdigest())
        return out

    def test_no_value_and_no_hash_in_any_output(self):
        new = changed(lambda s: (instance(s, KEY)["attributes"].update(hidden=HIDDEN_B),
                                 instance(s, KEY).update(private=PRIVATE[::-1]),
                                 s["outputs"]["smtp_login"].update(value=HIDDEN_A)))
        forbidden = self.forbidden()
        for a, b in ((base_state(), new), (base_state(), base_state()), (new, base_state())):
            for extra in ((), ("--all",)):
                code, out, err = run(a, b, *extra)
                for blob in (out, err):
                    for value in forbidden:
                        self.assertNotIn(value, blob)
                    self.assertIsNone(re.search(r"[0-9a-fA-F]{32,}", blob))
                    self.assertIsNone(re.search(r"[A-Za-z0-9+/]{40,}={0,2}", blob))


COPY = ROOT / "bin/terraform-state-copy"
FAKE_TERRAFORM = """import os
import sys

args = sys.argv[1:]
with open(os.environ["FAKE_TF_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(args[1:]) + "\\n")
if "init" in args:
    sys.exit(int(os.environ.get("FAKE_TF_INIT_RC", "0")))
if args[-2:] == ["state", "pull"]:
    with open(os.environ["FAKE_TF_PULL"], encoding="utf-8") as f:
        sys.stdout.write(f.read())
    sys.exit(int(os.environ.get("FAKE_TF_PULL_RC", "0")))
sys.exit(3)
"""


class StateCopyTest(unittest.TestCase):
    """bin/terraform-state-copy: the copy of the local state of bootstrap/state
    into its key, and its read back before the bucket policy goes on (task 1.6).
    A fake terraform stands in for init and state pull."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "root"
        self.root.mkdir()
        (self.root / "terraform.tfstate").write_text(json.dumps(base_state()))
        self.pull = self.tmp / "pull.json"
        self.pull.write_text(json.dumps(base_state()))
        fake = self.tmp / "terraform"
        fake.write_text("#!" + sys.executable + "\n" + FAKE_TERRAFORM)
        fake.chmod(0o755)
        self.log = self.tmp / "calls"
        self.env = dict(os.environ, TERRAFORM=str(fake), FAKE_TF_LOG=str(self.log), FAKE_TF_PULL=str(self.pull))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def copy(self, **env):
        r = subprocess.run([sys.executable, "-I", str(COPY), str(self.root)],
                           env={**self.env, **env}, capture_output=True, text=True, check=False)
        out = r.stdout + r.stderr
        for value in VALUES:
            self.assertNotIn(value, out)
        return r.returncode, out

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_equal(self):
        code, out = self.copy()
        self.assertEqual(code, 0, out)
        self.assertIn("equals the local state", out)
        self.assertEqual(self.calls(), [
            "init -migrate-state -force-copy -input=false -lockfile=readonly -no-color",
            "state pull",
        ])

    def test_the_key_differs(self):
        changed = base_state()
        changed["resources"][0]["instances"][0]["attributes"]["hidden"] = HIDDEN_B
        self.pull.write_text(json.dumps(changed))
        code, out = self.copy()
        self.assertEqual(code, 1, out)
        self.assertIn("module.aws.aws_iam_access_key.smtp_user", out)
        self.assertIn("stays off", out)

    def test_a_failed_init_stops_before_the_pull(self):
        code, out = self.copy(FAKE_TF_INIT_RC="1")
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.calls()), 1)

    def test_a_failed_pull_stops(self):
        code, out = self.copy(FAKE_TF_PULL_RC="1")
        self.assertEqual(code, 1, out)

    def test_an_empty_key_stops(self):
        self.pull.write_text("")
        code, out = self.copy()
        self.assertEqual(code, 1, out)

    def test_the_override_still_in_the_root_stops(self):
        (self.root / "backend_override.tf").write_text("terraform {}\n")
        code, out = self.copy()
        self.assertEqual(code, 2, out)
        self.assertEqual(self.calls(), [])

    def test_no_local_state_stops(self):
        (self.root / "terraform.tfstate").unlink()
        code, out = self.copy()
        self.assertEqual(code, 2, out)
        self.assertEqual(self.calls(), [])

    def test_the_pulled_state_is_deleted(self):
        before = set(Path(tempfile.gettempdir()).glob("state-copy-*"))
        self.copy()
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("state-copy-*")), before)


BOUNDARY_CHECK = ROOT / "bin/terraform-boundary-check"
FAKE_TF_OUTPUT = """import os
import sys
if sys.argv[2:4] != ["output", "-json"]:
    sys.exit(9)
rc = int(os.environ.get("FAKE_TF_OUTPUT_RC", "0"))
if rc == 0:
    with open(os.environ["FAKE_TF_OUTPUT"], encoding="utf-8") as f:
        sys.stdout.write(f.read())
sys.exit(rc)
"""
FAKE_AWS = """import json
import os
import sys
args = sys.argv[1:]
request = json.loads(args[args.index("--cli-input-json") + 1])
role = request["PolicySourceArn"].rsplit("/", 1)[1]
with open(os.environ["FAKE_AWS_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"role": role, "actions": request["ActionNames"]}) + "\\n")
sys.stderr.write("example error naming " + request["PolicySourceArn"] + "\\n")
rc = int(os.environ.get("FAKE_AWS_RC", "0"))
if rc:
    sys.exit(rc)
allow = set(filter(None, os.environ.get("FAKE_AWS_ALLOW", "").split(",")))
drop = set(filter(None, os.environ.get("FAKE_AWS_DROP", "").split(",")))
results = []
for action in request["ActionNames"]:
    if action in drop:
        continue
    if role + "|" + action in allow:
        decision, boundary = "allowed", True
    elif action.startswith(("sso:", "iam:Get", "iam:List")) or "SAML" in action:
        decision, boundary = "implicitDeny", True
    else:
        decision, boundary = "explicitDeny", False
    results.append({"EvalActionName": action, "EvalDecision": decision,
                    "PermissionsBoundaryDecisionDetail": {"AllowedByPermissionsBoundary": boundary},
                    "MatchedStatements": [{"SourcePolicyId": "example-policy-document"}]})
json.dump({"EvaluationResults": results, "IsTruncated": False}, sys.stdout)
"""
EXAMPLE_ACCOUNT = "0" * 12
ROLE_KEYS = ("bootstrap/aws-identity:apply", "bootstrap/state:apply", "bootstrap/state:plan", "prod/aws:plan")


def role_name(key):
    root, kind = key.split(":")
    return "tnwks-tf-" + root.replace("/", "-") + "-" + kind


class BoundaryCheckTest(unittest.TestCase):
    """bin/terraform-boundary-check (task 1.5), with a fake terraform and a
    fake AWS CLI. The example account number must never reach the output."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="boundary-check-test-"))
        self.log = self.dir / "aws.log"
        self.summary = self.dir / "summary.md"
        self.outputs = self.dir / "outputs.json"
        arn = "arn:aws:iam::" + EXAMPLE_ACCOUNT
        self.write_outputs({
            "ci_role_arns": {"sensitive": False, "value": {k: arn + ":role/" + role_name(k) for k in ROLE_KEYS}},
            "boundary_policy_arn": {"sensitive": False, "value": arn + ":policy/tnwks-tf-boundary"},
            "region": {"sensitive": False, "value": "us-west-2"},
        })
        fakes = {}
        for name, body in (("terraform", FAKE_TF_OUTPUT), ("aws", FAKE_AWS)):
            path = self.dir / name
            path.write_text("#!" + sys.executable + "\n" + body)
            path.chmod(0o755)
            fakes[name] = str(path)
        self.env = dict(os.environ, TERRAFORM=fakes["terraform"], AWS_CLI=fakes["aws"], FAKE_AWS_LOG=str(self.log),
                        FAKE_TF_OUTPUT=str(self.outputs), GITHUB_STEP_SUMMARY=str(self.summary))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write_outputs(self, outputs):
        self.outputs.write_text(json.dumps(outputs))

    def check(self, **env):
        r = subprocess.run([sys.executable, "-I", str(BOUNDARY_CHECK), str(self.dir)],
                           env=dict(self.env, **env), capture_output=True, text=True, check=False)
        summary = self.summary.read_text() if self.summary.exists() else ""
        everything = r.stdout + r.stderr + summary
        self.assertNotIn(EXAMPLE_ACCOUNT, everything)
        self.assertNotIn("arn:", everything)
        self.assertNotIn("example-policy-document", everything)
        self.assertNotIn("example error", everything)
        return r.returncode, r.stdout + r.stderr, summary

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_all_denied(self):
        code, out, summary = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("0 faults", out)
        self.assertIn("## Boundary check", summary)
        self.assertIn("sso:CreateAccountAssignment", summary)
        self.assertEqual(len(self.calls()), len(ROLE_KEYS) * 6 + 3)

    def test_a_create_without_the_boundary_fails(self):
        code, out, _ = self.check(FAKE_AWS_ALLOW="tnwks-tf-prod-aws-plan|iam:CreateRole")
        self.assertEqual(code, 1)
        self.assertIn("prod/aws:plan", out)
        self.assertIn("iam:CreateRole is allowed", out)

    def test_a_key_deletion_fails(self):
        code, out, _ = self.check(FAKE_AWS_ALLOW="tnwks-tf-bootstrap-aws-identity-apply|kms:ScheduleKeyDeletion")
        self.assertEqual(code, 1)
        self.assertIn("kms:ScheduleKeyDeletion is allowed", out)

    def test_the_state_root_may_change_but_not_delete_the_boundary(self):
        code, out, _ = self.check(FAKE_AWS_ALLOW="tnwks-tf-bootstrap-state-apply|iam:CreatePolicyVersion")
        self.assertEqual(code, 0, out)
        state = [c for c in self.calls() if c["role"] == "tnwks-tf-bootstrap-state-apply" and "iam:DeletePolicy" in c["actions"]]
        self.assertEqual(state, [{"role": "tnwks-tf-bootstrap-state-apply", "actions": ["iam:DeletePolicy"]}])
        self.log.unlink()
        code, out, _ = self.check(FAKE_AWS_ALLOW="tnwks-tf-bootstrap-state-apply|iam:DeletePolicy")
        self.assertEqual(code, 1)

    def test_another_role_may_not_change_the_boundary(self):
        code, out, _ = self.check(FAKE_AWS_ALLOW="tnwks-tf-bootstrap-aws-identity-apply|iam:SetDefaultPolicyVersion")
        self.assertEqual(code, 1)
        self.assertIn("bootstrap/aws-identity:apply", out)

    def test_identity_center_only_reports(self):
        code, out, summary = self.check(FAKE_AWS_ALLOW="tnwks-tf-bootstrap-aws-identity-apply|sso:CreateAccountAssignment")
        self.assertEqual(code, 0, out)
        self.assertIn("sso:CreateAccountAssignment is allowed", out)
        self.assertIn("| iam:CreateRole | explicitDeny | denies |", summary)

    def test_a_failed_simulation_fails_closed(self):
        code, out, summary = self.check(FAKE_AWS_RC="255")
        self.assertEqual(code, 1)
        self.assertIn("the AWS CLI exited 255", out)
        self.assertIn("not known", summary)

    def test_a_missing_decision_fails_closed(self):
        code, out, _ = self.check(FAKE_AWS_DROP="iam:DeletePolicy")
        self.assertEqual(code, 1)
        self.assertIn("iam:DeletePolicy is no decision", out)

    def test_bad_outputs_stop(self):
        code, out, _ = self.check(FAKE_TF_OUTPUT_RC="1")
        self.assertEqual(code, 2)
        self.assertEqual(self.calls(), [])
        self.write_outputs({"region": {"value": "us-west-2"}})
        code, out, _ = self.check()
        self.assertEqual(code, 2)
        self.write_outputs({"ci_role_arns": {"value": {}}, "boundary_policy_arn": {"value": "x"}, "region": {"value": "r"}})
        code, out, _ = self.check()
        self.assertEqual(code, 2)
        self.assertEqual(self.calls(), [])

    def test_without_a_summary_file(self):
        env = {k: v for k, v in self.env.items() if k != "GITHUB_STEP_SUMMARY"}
        r = subprocess.run([sys.executable, "-I", str(BOUNDARY_CHECK), str(self.dir)], env=env,
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.summary.exists())


if __name__ == "__main__":
    unittest.main()
