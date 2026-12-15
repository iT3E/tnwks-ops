"""Tests for .github/scripts/terraform-plan-gate.py, the plan gate of
effort 0018 (contract C3): plan JSON samples in the form of
terraform show -json, with example values only.

    python3 -m unittest discover -s .github/scripts -p test_terraform_plan_gate.py -v
"""
from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("plan_gate", str(HERE / "terraform-plan-gate.py"))
spec = importlib.util.spec_from_loader("plan_gate", loader)
gate = importlib.util.module_from_spec(spec)
# dataclasses look the module up by name.
sys.modules["plan_gate"] = gate
loader.exec_module(gate)

# Values that must never reach the log or the summary.
HIDDEN = "example-hidden-plan-value"
IMPORT_ID = "example-import-id-9876543210"


def change(address, actions, importing=False, mode="managed", previous=None, reason=None):
    rc = {
        "address": address,
        "mode": mode,
        "type": address.split(".")[-2] if "." in address else address,
        "name": address.split(".")[-1].split("[")[0],
        "provider_name": "registry.terraform.io/hashicorp/example",
        "change": {
            "actions": actions,
            "before": None if actions == ["create"] else {"value": HIDDEN},
            "after": None if actions == ["delete"] else {"value": HIDDEN},
            "after_unknown": {},
            "before_sensitive": {"value": True},
            "after_sensitive": {"value": True},
        },
    }
    if importing:
        rc["change"]["importing"] = {"id": IMPORT_ID}
    if previous:
        rc["previous_address"] = previous
    if reason:
        rc["action_reason"] = reason
    return rc


def plan(*changes):
    return {"format_version": "1.2", "terraform_version": "1.17.1", "resource_changes": list(changes)}


GUARDED = "module.identity.aws_organizations_account.prod"

IMPORT_ONLY = plan(
    change("module.aws.aws_s3_bucket.this[\"example\"]", ["no-op"], importing=True),
    change("module.aws.aws_iam_role.example", ["no-op"], importing=True),
    change("data.aws_caller_identity.current", ["read"], mode="data"),
)
UNLISTED_CREATE = plan(
    change("module.aws.aws_iam_role.example", ["no-op"], importing=True),
    change("module.aws.aws_s3_bucket.copy", ["create"]),
)
UNLISTED_UPDATE = plan(
    change("module.unifi.unifi_wlan.main", ["update"], importing=True),
)
GUARDED_REPLACE = plan(
    change(GUARDED, ["delete", "create"], importing=True, reason="replace_because_cannot_update"),
)
ROW_1 = plan(
    change("module.aws.aws_iam_access_key.smtp_user", ["delete", "create"], importing=True,
           reason="replace_by_request"),
    change("module.aws.terraform_data.cognito_mfa", ["create"]),
    change("module.aws.terraform_data.admin_managed_login", ["create"]),
    change("module.aws.terraform_data.viewer_managed_login", ["create"]),
)
ROW_1_RESIDUALS = """
[[residual]]
address = "module.aws.aws_iam_access_key.smtp_user"
action = "replace"
reason = "Row 1"

[[residual]]
address = "module.aws.terraform_data.cognito_mfa"
action = "create"

[[residual]]
address = "module.aws.terraform_data.*_managed_login"
action = "create"
"""


def residuals(text):
    with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
        f.write(text)
    path = Path(f.name)
    try:
        return gate.load_residuals(path)
    finally:
        path.unlink()


def run(plan_doc, residual_text=None):
    """Runs main() as the CLI does; returns (exit code, stdout, stderr, summary)."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "tfplan.json"
        p.write_text(json.dumps(plan_doc))
        args = ["--plan", str(p), "--summary", str(Path(d) / "summary.md")]
        if residual_text is not None:
            (Path(d) / "plan-gate.toml").write_text(residual_text)
            args += ["--residuals", str(Path(d) / "plan-gate.toml")]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gate.main(args)
        summary = (Path(d) / "summary.md").read_text() if (Path(d) / "summary.md").exists() else ""
    return code, out.getvalue(), err.getvalue(), summary


class Rule(unittest.TestCase):
    def test_imports_with_no_action_pass(self):
        code, out, _, summary = run(IMPORT_ONLY)
        self.assertEqual(code, 0, out)
        self.assertIn("Plan gate: pass. 2 to import", out)
        self.assertIn("2 to import", summary)

    def test_unlisted_create_fails(self):
        code, out, _, _ = run(UNLISTED_CREATE)
        self.assertEqual(code, 1)
        self.assertIn("create: module.aws.aws_s3_bucket.copy", out)

    def test_unlisted_update_fails(self):
        code, out, _, _ = run(UNLISTED_UPDATE)
        self.assertEqual(code, 1)
        self.assertIn("import, then update: module.unifi.unifi_wlan.main", out)

    def test_replace_of_a_guarded_address_fails(self):
        code, out, _, _ = run(GUARDED_REPLACE, "")
        self.assertEqual(code, 1)
        self.assertIn(f"import, then replace: {GUARDED}", out)

    def test_a_listed_entry_of_another_action_does_not_allow_it(self):
        text = f'[[residual]]\naddress = "{GUARDED}"\naction = "update"\n'
        self.assertEqual(run(GUARDED_REPLACE, text)[0], 1)

    def test_unlisted_delete_fails(self):
        self.assertEqual(run(plan(change("module.aws.aws_s3_bucket.old", ["delete"])))[0], 1)

    def test_create_then_delete_is_a_replace(self):
        p = plan(change("module.aws.aws_iam_access_key.smtp_user", ["create", "delete"]))
        text = '[[residual]]\naddress = "module.aws.aws_iam_access_key.smtp_user"\naction = "replace"\n'
        self.assertEqual(run(p, text)[0], 0)

    def test_forget_needs_an_entry_and_has_no_word(self):
        p = plan(change("module.aws.aws_s3_bucket.old", ["forget"]))
        self.assertEqual(run(p)[0], 1)

    def test_listed_residuals_pass(self):
        code, out, _, summary = run(ROW_1, ROW_1_RESIDUALS)
        self.assertEqual(code, 0, out)
        self.assertIn("1 to import, 4 allowed by the residual list, 0 not allowed", out)
        self.assertIn("import, then replace: module.aws.aws_iam_access_key.smtp_user", out)
        self.assertIn("**Plan gate: pass.**", summary)

    def test_one_unlisted_change_fails_the_whole_plan(self):
        p = plan(*ROW_1["resource_changes"], change("module.aws.aws_sns_topic.extra", ["create"]))
        code, out, _, summary = run(p, ROW_1_RESIDUALS)
        self.assertEqual(code, 1)
        self.assertIn("1 not allowed", out)
        self.assertIn("**Plan gate: fail.**", summary)

    def test_unmatched_entries_are_listed_but_pass(self):
        text = ROW_1_RESIDUALS + '\n[[residual]]\naddress = "module.unifi.unifi_wlan.main"\naction = "update"\n'
        code, out, _, _ = run(ROW_1, text)
        self.assertEqual(code, 0)
        self.assertIn("Residual entries that match no change:\n  update: module.unifi.unifi_wlan.main", out)

    def test_no_op_and_move_pass(self):
        p = plan(
            change("module.a.aws_s3_bucket.kept", ["no-op"]),
            change("module.aws.aws_iam_policy.ses_sender", ["no-op"], previous="aws_iam_policy.ses_sender"),
        )
        code, out, _, _ = run(p)
        self.assertEqual(code, 0)
        self.assertIn("1 to move", out)

    def test_a_moved_object_that_changes_needs_an_entry(self):
        p = plan(change("module.aws.aws_iam_policy.ses_sender", ["update"], previous="aws_iam_policy.ses_sender"))
        self.assertEqual(run(p)[0], 1)

    def test_data_reads_are_not_changes(self):
        p = plan(change("data.sops_file.secrets", ["read"], mode="data"))
        self.assertEqual(run(p)[0], 0)

    def test_empty_plan_passes(self):
        code, out, _, _ = run(plan())
        self.assertEqual(code, 0)
        self.assertIn("0 to import", out)

    def test_missing_list_means_imports_only(self):
        code, out, _, _ = run(UNLISTED_CREATE)
        self.assertEqual(code, 1)
        self.assertIn("no residual list, so imports only", out)


class Patterns(unittest.TestCase):
    def match(self, pattern, address):
        return bool(gate.pattern_regex(pattern).fullmatch(address))

    def test_star_in_brackets_matches_any_key(self):
        p = "module.healthchecks.healthchecksio_check.this[*]"
        self.assertTrue(self.match(p, 'module.healthchecks.healthchecksio_check.this["homelab-wsl"]'))
        self.assertTrue(self.match(p, 'module.healthchecks.healthchecksio_check.this["a.example"]'))
        self.assertTrue(self.match(p, "module.healthchecks.healthchecksio_check.this[3]"))
        self.assertFalse(self.match(p, "module.healthchecks.healthchecksio_check.other[3]"))

    def test_star_in_a_name_stays_in_that_name(self):
        p = "module.aws.terraform_data.*_managed_login"
        self.assertTrue(self.match(p, "module.aws.terraform_data.admin_managed_login"))
        self.assertFalse(self.match(p, "module.aws.terraform_data.x.y_managed_login"))
        self.assertFalse(self.match(p, "module.aws.terraform_data.admin_managed_login_extra"))
        p = "module.cf_domain_*.cloudflare_ruleset.waf_custom_rules"
        self.assertTrue(self.match(p, "module.cf_domain_example_com.cloudflare_ruleset.waf_custom_rules"))
        self.assertFalse(self.match(p, "module.cf_domain_a.module.b.cloudflare_ruleset.waf_custom_rules"))

    def test_a_star_never_crosses_modules(self):
        self.assertFalse(self.match("module.aws.*", "module.aws.module.inner.aws_s3_bucket.this"))
        self.assertFalse(self.match("module.*.aws_s3_bucket.this", "module.a.module.b.aws_s3_bucket.this"))

    def test_other_characters_are_literal(self):
        self.assertFalse(self.match("module.aws.aws_s3_bucket.a", "module.aws.aws_s3_bucketxa"))
        self.assertTrue(self.match('this["a.b"]', 'this["a.b"]'))


class Inputs(unittest.TestCase):
    def test_bad_action_is_an_error(self):
        code, _, err, summary = run(plan(), '[[residual]]\naddress = "a.b"\naction = "destroy"\n')
        self.assertEqual(code, 2)
        self.assertIn("action must be one of create, update, delete, replace", err)
        self.assertIn("**Plan gate: fail.**", summary)

    def test_unknown_keys_are_errors(self):
        self.assertEqual(run(plan(), '[[residual]]\naddress = "a.b"\naction = "create"\ncount = 2\n')[0], 2)
        self.assertEqual(run(plan(), 'residuals = []\n')[0], 2)

    def test_entry_needs_an_address(self):
        self.assertEqual(run(plan(), '[[residual]]\naction = "create"\n')[0], 2)

    def test_bad_toml_is_an_error(self):
        self.assertEqual(run(plan(), '[[residual]\n')[0], 2)

    def test_an_empty_list_is_imports_only(self):
        self.assertEqual(residuals(""), [])
        self.assertEqual(run(UNLISTED_CREATE, "")[0], 1)

    def test_entries_load(self):
        got = residuals(ROW_1_RESIDUALS)
        self.assertEqual([(r.address, r.action) for r in got][0], ("module.aws.aws_iam_access_key.smtp_user", "replace"))
        self.assertEqual(got[0].reason, "Row 1")

    def test_not_a_plan_is_an_error(self):
        self.assertEqual(run({"resource_changes": []})[0], 2)
        self.assertEqual(run([])[0], 2)
        self.assertEqual(run({"format_version": "1.2", "resource_changes": {}})[0], 2)

    def test_unreadable_plan_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tfplan.json"
            p.write_text("{not json")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(gate.main(["--plan", str(p), "--summary", str(Path(d) / "s.md")]), 2)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(gate.main(["--plan", str(Path(d) / "missing.json"), "--summary", str(Path(d) / "s.md")]), 2)


class NoValues(unittest.TestCase):
    def test_log_and_summary_hold_no_value(self):
        for doc, text in ((ROW_1, ROW_1_RESIDUALS), (UNLISTED_CREATE, None), (GUARDED_REPLACE, ""), (IMPORT_ONLY, None)):
            code, out, err, summary = run(doc, text)
            for blob in (out, err, summary):
                self.assertNotIn(HIDDEN, blob)
                self.assertNotIn(IMPORT_ID, blob)


if __name__ == "__main__":
    unittest.main()
