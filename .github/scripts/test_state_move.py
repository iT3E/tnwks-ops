"""Tests for .github/scripts/state-move.py.

    python3 -m unittest discover -s .github/scripts -p test_state_move.py -v

Stdlib only. The git tests make a throwaway repository; sops, aws and the
GitHub API are fakes. Each value in the tests is an example, and the tests
check that no value reaches the output.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("state_move", HERE / "state-move.py")
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)

EXAMPLE_VALUE = "example-value-never-printed"
RUN_URL = "https://github.com/example-org/example-repo/actions/runs/123"

CFG = textwrap.dedent('''
    organization = "example-org"
    baseline_before = "2026-11-26T00:00:00Z"
    bucket = "example-bucket"
    other_workspaces = ["ws-other"]

    [roots."bootstrap/aws-identity"]
    workspace = "ws-identity"
    evidence = "remote-hand"
    after = "state-admin"

    [roots."prod/healthchecks"]
    workspace = "ws-healthchecks"
    evidence = "local-ci"

    [roots."prod/aws"]
    workspace = "ws-aws"
    evidence = "remote-ci"
''')

DOMAINS = textwrap.dedent('''
    [groups.terraform.healthchecks]
    title = "Healthchecks"
    root = "prod/healthchecks"
    runner = "tnwks-ops-runner"
    backend = "move"
    lock = "healthchecks-terraform"
    plan_role = "tnwks-tf-prod-healthchecks-plan"
    apply_role = "tnwks-tf-prod-healthchecks-apply"
    plan_gate = true
    mask_sops = ["secrets.sops.yaml"]
    paths = ["infrastructure/terraform/environments/prod/healthchecks/**"]

    [groups.terraform.aws]
    title = "AWS"
    root = "prod/aws"
    runner = "ubuntu-26.04"
    backend = "local"
    plan_role = "tnwks-tf-prod-aws-plan"
    apply_role = "tnwks-tf-prod-aws-apply"
    paths = ["infrastructure/terraform/environments/prod/aws/**"]

    [groups.terraform.state]
    title = "State"
    root = "bootstrap/state"
    runner = "ubuntu-26.04"
    backend = "move"
    plan_role = "tnwks-tf-bootstrap-state-plan"
    apply_role = "tnwks-tf-bootstrap-state-apply"
    paths = ["infrastructure/terraform/environments/bootstrap/state/**"]

    [groups.terraform.identity]
    title = "AWS identity"
    root = "bootstrap/aws-identity"
    runner = "ubuntu-26.04"
    backend = "move"
    plan_role = "tnwks-tf-bootstrap-aws-identity-plan"
    apply_role = "tnwks-tf-bootstrap-aws-identity-apply"
    paths = ["infrastructure/terraform/environments/bootstrap/aws-identity/**"]
''')

MOVE = '\n[[step]]\nid = "move-healthchecks"\nkind = "move"\nroot = "prod/healthchecks"\n'
MOVE_IDENTITY = '\n[[step]]\nid = "move-identity"\nkind = "move"\nroot = "bootstrap/aws-identity"\n'
STEP0 = textwrap.dedent('''
    [[step]]
    id = "step0"
    kind = "step0"
    root = "bootstrap/state"
    remote_root = "bootstrap/aws-identity"
    temporary_role = "example-step0-role"
    remote_addresses = ["module.identity.aws_iam_role.step0[0]", "module.identity.aws_iam_role_policy.step0[0]"]
    policy_address = "module.state.aws_s3_bucket_policy.state[0]"
''')
HANDOFF = textwrap.dedent('''
    [[step]]
    id = "handoff-aws-smtp"
    kind = "handoff"
    root = "prod/aws"

    [[step.set]]
    output = "smtp_password"
    file = "kubernetes/apps/example/secret.sops.yaml"
    key = '["stringData"]["password"]'

    [[step.unset]]
    file = "infrastructure/terraform/environments/prod/aws/secrets.sops.yaml"
    key = '["smtp_old"]'
''')


def cfg(*extra: str) -> dict:
    return tomllib.loads(CFG + "".join(extra))


def domains(**backends: str) -> dict:
    d = tomllib.loads(DOMAINS)
    for name, value in backends.items():
        d["groups"]["terraform"][name]["backend"] = value
    return d


def quiet(fn, *a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*a, **kw)
    return result, out.getvalue()


class Validate(unittest.TestCase):
    def test_good(self):
        self.assertEqual(sm.validate(cfg(MOVE, STEP0, HANDOFF)), [])

    def test_the_repository_file(self):
        self.assertEqual(sm.validate(tomllib.loads((ROOT / sm.CONFIG).read_text())), [])
        code, _ = quiet(sm.main, ["validate"])
        self.assertEqual(code, 0)

    def test_errors(self):
        cases = {
            "the id is not unique": MOVE + MOVE,
            "kind is one of": '\n[[step]]\nid = "x"\nkind = "apply"\nroot = "prod/aws"\n',
            "root is not in [roots]": '\n[[step]]\nid = "x"\nkind = "move"\nroot = "prod/unifi"\n',
            "unknown keys": '\n[[step]]\nid = "x"\nkind = "move"\nroot = "prod/aws"\nvalue = "y"\n',
            "done is the URL of a run": '\n[[step]]\nid = "x"\nkind = "cleanup"\ndone = "yes"\n',
            "file is a .sops.yaml path": '\n[[step]]\nid = "x"\nkind = "handoff"\nroot = "prod/aws"\n[[step.unset]]\nfile = "../a.sops.yaml"\nkey = \'["a"]\'\n',
            "key is a sops path": '\n[[step]]\nid = "x"\nkind = "handoff"\nroot = "prod/aws"\n[[step.unset]]\nfile = "a.sops.yaml"\nkey = "a.b"\n',
            "no set and no unset": '\n[[step]]\nid = "x"\nkind = "handoff"\nroot = "prod/aws"\n',
            "temporary_role": STEP0.replace("example-step0-role", "bad role"),
        }
        for want, extra in cases.items():
            with self.subTest(want=want):
                errors = sm.validate(cfg(extra))
                self.assertTrue(any(want in e for e in errors), errors)

    def test_top_level(self):
        bad = tomllib.loads(CFG.replace('"2026-11-26T00:00:00Z"', '"yesterday"').replace('bucket = "example-bucket"\n', ""))
        errors = sm.validate(bad)
        self.assertIn("bucket: missing", errors)
        self.assertTrue(any("baseline_before" in e for e in errors))


class RootBaseline(unittest.TestCase):
    def with_root_baseline(self, value):
        return tomllib.loads(CFG.replace('after = "state-admin"\n', f'after = "state-admin"\nbaseline_before = "{value}"\n', 1))

    def test_a_root_may_move_its_baseline_later(self):
        c = self.with_root_baseline("2026-12-17T11:45:00Z")
        self.assertEqual(sm.validate(c), [])
        self.assertEqual(sm.root_baseline(c, "bootstrap/aws-identity"), "2026-12-17T11:45:00Z")
        self.assertEqual(sm.root_baseline(c, "prod/healthchecks"), "2026-11-26T00:00:00Z")

    def test_never_earlier_and_always_a_time(self):
        self.assertTrue(any("before the top-level" in e for e in sm.validate(self.with_root_baseline("2026-11-01T00:00:00Z"))))
        self.assertTrue(any("not an ISO 8601" in e for e in sm.validate(self.with_root_baseline("soon"))))


class SelectPush(unittest.TestCase):
    def test_nothing(self):
        out = sm.select_push(cfg(), cfg(), domains(), [])
        self.assertEqual(out["step"], "none")
        self.assertEqual(json.loads(out["matrix"]), [])

    def test_one_move(self):
        out = sm.select_push(cfg(), cfg(MOVE), domains(), ["prod/healthchecks"])
        self.assertEqual((out["step"], out["entry"], out["root"], out["write"]),
                         ("move", "move-healthchecks", "prod/healthchecks", "prod"))
        self.assertEqual(out["runner"], "tnwks-ops-runner")
        (m,) = json.loads(out["matrix"])
        self.assertEqual(m["workspace"], "ws-healthchecks")
        self.assertEqual(m["evidence"], "local-ci")
        self.assertEqual(m["evidence_job"], "terraform / Apply Healthchecks")
        self.assertEqual(m["lock"], "healthchecks-terraform")
        self.assertEqual(m["mask_sops"], ["secrets.sops.yaml"])
        self.assertEqual(m["key"], "prod/healthchecks/terraform.tfstate")
        self.assertFalse(m["admin_env"])
        self.assertNotIn("paths", m)

    def test_the_move_of_aws_identity_writes_in_state_admin(self):
        out = sm.select_push(cfg(), cfg(MOVE_IDENTITY), domains(), [])
        self.assertEqual(out["write"], "admin")
        self.assertTrue(json.loads(out["matrix"])[0]["admin_env"])

    def test_a_move_needs_backend_move(self):
        with self.assertRaisesRegex(sm.Stop, 'backend = "local"'):
            sm.select_push(cfg(), cfg(MOVE), domains(healthchecks="local"), [])

    def test_a_moved_root_does_not_move_again(self):
        moved = CFG.replace('workspace = "ws-healthchecks"\n', 'workspace = "ws-healthchecks"\nversion_id = "sv-example1"\n')
        with self.assertRaisesRegex(sm.Stop, "has moved already"):
            sm.select_push(cfg(), tomllib.loads(moved + MOVE), domains(), [])

    def test_two_new_steps_stop(self):
        with self.assertRaisesRegex(sm.Stop, "one new step per push"):
            sm.select_push(cfg(), cfg(MOVE, MOVE_IDENTITY), domains(), [])

    def test_a_done_or_old_step_does_not_run(self):
        self.assertEqual(sm.select_push(cfg(MOVE), cfg(MOVE), domains(), [])["step"], "none")
        done = MOVE + f'done = "{RUN_URL}"\n'
        self.assertEqual(sm.select_push(cfg(), cfg(done), domains(), [])["step"], "none")

    def test_step0(self):
        out = sm.select_push(cfg(), cfg(STEP0), domains(), [])
        self.assertEqual((out["step"], out["root"], out["write"]), ("step0", "bootstrap/state", "prod"))
        (m,) = json.loads(out["matrix"])
        self.assertEqual(m["remote_workspace"], "ws-identity")
        self.assertEqual(m["remote_action"], "create")
        self.assertEqual(m["temporary_role"], "example-step0-role")
        self.assertEqual(m["policy_address"], "module.state.aws_s3_bucket_policy.state[0]")
        self.assertEqual(m["lock_workspaces"].split("\n"), ["ws-aws", "ws-healthchecks", "ws-other"])
        self.assertEqual(m["apply_role"], "tnwks-tf-bootstrap-state-apply")
        self.assertTrue(m["admin_env"])

    def test_plan_check_names_changed_attributes_not_values(self):
        plan = {"resource_changes": [{
            "address": "m.r", "mode": "managed",
            "change": {"actions": ["update"],
                       "before": {"a": "old-secret", "b": "same", "d": {"x": 1}},
                       "after": {"a": "new-secret", "b": "same", "d": {"x": 1}},
                       "after_unknown": {"c": True, "d": {"x": False}}}}]}
        (line,) = sm.plan_check(plan, {"create"}, [])
        self.assertEqual(line, "update m.r (attributes: a, c)")
        self.assertNotIn("secret", line)

    def test_step0_cleanup(self):
        extra = STEP0.replace('id = "step0"\nkind = "step0"', 'id = "step0-cleanup"\nkind = "step0-cleanup"')
        extra = extra.replace('policy_address = "module.state.aws_s3_bucket_policy.state[0]"\n', "")
        out = sm.select_push(cfg(), cfg(extra), domains(state="state-admin"), [])
        (m,) = json.loads(out["matrix"])
        self.assertEqual((m["remote_action"], m["lock_workspaces"]), ("delete", "ws-identity"))


    def test_step0_cleanup_waits_for_step0(self):
        extra = STEP0.replace('id = "step0"\nkind = "step0"', 'id = "step0-cleanup"\nkind = "step0-cleanup"')
        extra = extra.replace('policy_address = "module.state.aws_s3_bucket_policy.state[0]"\n', "")
        with self.assertRaisesRegex(sm.Stop, 'bootstrap/state has backend = "move", not "state-admin"'):
            sm.select_push(cfg(), cfg(extra), domains(), [])

    def test_step0_steps_stop_once_the_remote_root_moved(self):
        moved = CFG.replace('workspace = "ws-identity"\n', 'workspace = "ws-identity"\nversion_id = "sv-example1"\n')
        assert moved != CFG
        extra = STEP0.replace('id = "step0"\nkind = "step0"', 'id = "step0-cleanup"\nkind = "step0-cleanup"')
        extra = extra.replace('policy_address = "module.state.aws_s3_bucket_policy.state[0]"\n', "")
        with self.assertRaisesRegex(sm.Stop, "bootstrap/aws-identity has moved already"):
            sm.select_push(tomllib.loads(moved), tomllib.loads(moved + extra), domains(state="state-admin"), [])
        with self.assertRaisesRegex(sm.Stop, "bootstrap/aws-identity has moved already"):
            sm.select_push(tomllib.loads(moved), tomllib.loads(moved + STEP0), domains(), [])
    def test_handoff_on_push_waits_for_deploy(self):
        out = sm.select_push(cfg(), cfg(HANDOFF), domains(), ["prod/aws"])
        self.assertEqual(out["step"], "none")

    def test_admin_apply(self):
        out = sm.select_push(cfg(), cfg(), domains(state="state-admin"), ["bootstrap/state", "prod/aws"])
        self.assertEqual((out["step"], out["root"], out["write"]), ("admin-apply", "bootstrap/state", "admin"))
        (m,) = json.loads(out["matrix"])
        self.assertEqual(m["apply_job"], "Write admin")

    def test_admin_apply_takes_its_handoffs(self):
        h = HANDOFF.replace('root = "prod/aws"', 'root = "bootstrap/state"', 1)
        out = sm.select_push(cfg(), cfg(h), domains(state="state-admin"), ["bootstrap/state"])
        self.assertEqual(json.loads(out["handoffs"]), ["handoff-aws-smtp"])

    def test_two_admin_roots_stop(self):
        with self.assertRaisesRegex(sm.Stop, "one state-admin root per push"):
            sm.select_push(cfg(), cfg(), domains(state="state-admin", identity="state-admin"),
                           ["bootstrap/state", "bootstrap/aws-identity"])

    def test_a_step_and_an_admin_change_stop(self):
        with self.assertRaisesRegex(sm.Stop, "in one push"):
            sm.select_push(cfg(), cfg(MOVE), domains(state="state-admin"), ["bootstrap/state"])

    def test_cleanup_needs_each_root_moved(self):
        c = '\n[[step]]\nid = "cleanup"\nkind = "cleanup"\n'
        with self.assertRaisesRegex(sm.Stop, "have not moved"):
            sm.select_push(cfg(), cfg(c), domains(), [])
        moved = CFG
        for ws in ("ws-identity", "ws-healthchecks", "ws-aws"):
            moved = moved.replace(f'workspace = "{ws}"\n', f'workspace = "{ws}"\nversion_id = "sv-example1"\n')
        out = sm.select_push(cfg(), tomllib.loads(moved + c), domains(), [])
        (m,) = json.loads(out["matrix"])
        self.assertEqual(m["delete_workspaces"].split("\n"), ["ws-identity", "ws-aws", "ws-healthchecks"])
        self.assertEqual((out["write"], out["runner"], out["slug"]), ("prod", "ubuntu-26.04", "cleanup"))

    def test_a_bad_file_is_bad(self):
        with self.assertRaises(sm.Bad):
            sm.select_push(cfg(), cfg(MOVE + MOVE), domains(), [])

    def test_parse_changes(self):
        text = 'terraform=[{"root": "prod/aws", "name": "aws"}]\nfiles=3\n'
        self.assertEqual(sm.parse_changes(text), ["prod/aws"])
        with self.assertRaises(sm.Bad):
            sm.parse_changes("files=0\n")


class SelectWorkflowRun(unittest.TestCase):
    def run_select(self, c, d, commits, ancestors):
        return sm.select_workflow_run(c, d, "a" * 40, commit_of=commits.get,
                                      ancestor=lambda a, b: a in ancestors)

    def test_a_due_handoff(self):
        out = self.run_select(cfg(HANDOFF), domains(), {"handoff-aws-smtp": "c1"}, {"c1"})
        self.assertEqual((out["step"], out["root"], out["runner"]), ("handoff", "prod/aws", "ubuntu-26.04"))
        self.assertEqual(json.loads(out["handoffs"]), ["handoff-aws-smtp"])
        self.assertEqual(json.loads(out["matrix"])[0]["apply_job"], "terraform / Apply AWS")

    def test_a_later_commit_is_not_due(self):
        out = self.run_select(cfg(HANDOFF), domains(), {"handoff-aws-smtp": "c2"}, {"c1"})
        self.assertEqual(out["step"], "none")

    def test_done_or_not_local_is_not_due(self):
        done = HANDOFF.replace('root = "prod/aws"\n', f'root = "prod/aws"\ndone = "{RUN_URL}"\n', 1)
        self.assertEqual(self.run_select(cfg(done), domains(), {"handoff-aws-smtp": "c1"}, {"c1"})["step"], "none")
        self.assertEqual(self.run_select(cfg(HANDOFF), domains(aws="state-admin"), {"handoff-aws-smtp": "c1"},
                                         {"c1"})["step"], "none")

    def test_two_roots_stop(self):
        other = HANDOFF.replace("handoff-aws-smtp", "handoff-hc").replace('root = "prod/aws"', 'root = "prod/healthchecks"', 1)
        with self.assertRaisesRegex(sm.Stop, "more than one root"):
            self.run_select(cfg(HANDOFF, other), domains(healthchecks="local"),
                            {"handoff-aws-smtp": "c1", "handoff-hc": "c1"}, {"c1"})


class Git(unittest.TestCase):
    def test_load_at_and_rotation_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            env = {**os.environ, "GIT_AUTHOR_NAME": "example", "GIT_AUTHOR_EMAIL": "example@example.invalid",
                   "GIT_COMMITTER_NAME": "example", "GIT_COMMITTER_EMAIL": "example@example.invalid"}
            run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env).stdout.strip()
            run("init", "-q", "-b", "main")
            path = repo / sm.CONFIG
            path.parent.mkdir(parents=True)
            path.write_text(CFG)
            run("add", "-A")
            run("commit", "-q", "-m", "one")
            first = run("rev-parse", "HEAD")
            path.write_text(CFG + HANDOFF)
            run("commit", "-q", "-am", "two")
            second = run("rev-parse", "HEAD")
            (repo / "other.txt").write_text("x")
            run("add", "-A")
            run("commit", "-q", "-m", "three")
            third = run("rev-parse", "HEAD")
            self.assertEqual(sm.load_at(first, sm.CONFIG, repo)["bucket"], "example-bucket")
            self.assertEqual(sm.load_at(first, "missing.toml", repo), {})
            self.assertEqual(sm.load_at("0" * 40, sm.CONFIG, repo), {})
            with self.assertRaises(sm.Bad):
                sm.load_at("1" * 40, sm.CONFIG, repo)
            self.assertEqual(sm.rotation_commit("handoff-aws-smtp", repo), second)
            self.assertIsNone(sm.rotation_commit("nothing", repo))
            self.assertTrue(sm.is_ancestor(second, third, repo))
            self.assertFalse(sm.is_ancestor(third, first, repo))


def rc(address, actions, importing=False, previous=None, mode="managed"):
    change = {"actions": actions}
    if importing:
        change["importing"] = {"id": EXAMPLE_VALUE}
    out = {"address": address, "mode": mode, "change": change}
    if previous:
        out["previous_address"] = previous
    return out


class PlanCheck(unittest.TestCase):
    def test_kinds(self):
        plan = {"resource_changes": [
            rc("a.x", ["create"]), rc("a.y", ["no-op"]), rc("data.a.z", ["read"], mode="data"),
            rc("a.i", ["no-op"], importing=True)]}
        self.assertEqual(sm.plan_check(plan, {"create", "import"}, []), [])
        self.assertEqual(sm.plan_check(plan, {"create"}, []), ["import a.i"])

    def test_only(self):
        plan = {"resource_changes": [rc("module.state.aws_s3_bucket_policy.state[0]", ["create"]),
                                     rc("module.state.aws_iam_role.x", ["create"])]}
        self.assertEqual(sm.plan_check(plan, {"create"}, ["module.state.aws_s3_bucket_policy.state[0]"]),
                         ["create module.state.aws_iam_role.x"])

    def test_update_delete_replace_move_fail(self):
        plan = {"resource_changes": [rc("a.u", ["update"]), rc("a.d", ["delete"]),
                                     rc("a.r", ["delete", "create"]), rc("a.m", ["no-op"], previous="a.old")]}
        self.assertEqual(sorted(sm.plan_check(plan, {"create", "import"}, [])),
                         ["delete a.d", "move a.m", "replace a.r", "update a.u"])

    def test_cli_prints_no_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "plan.json"
            p.write_text(json.dumps({"resource_changes": [rc("a.i", ["update"], importing=True)]}))
            code, text = quiet(sm.main, ["plan-check", "--plan", str(p), "--allow", "create"])
            self.assertEqual(code, 1)
            self.assertIn("import+update a.i", text)
            self.assertNotIn(EXAMPLE_VALUE, text)
            code, _ = quiet(sm.main, ["plan-check", "--plan", str(p), "--allow", "create,everything"])
            self.assertEqual(code, 2)


class ChangeDetail(unittest.TestCase):
    def test_names_paths_sensitivity_and_policy_shape_never_values(self):
        pb = json.dumps({"Statement": [{"Effect": "Allow", "Action": "sts:AssumeRole",
                                        "Principal": {"AWS": "arn:aws:iam::123456789012:root"},
                                        "Condition": {"ArnLike": {"aws:PrincipalArn": ["arn:aws:iam::123456789012:role/a"]}}}]})
        pa = json.dumps({"Statement": [{"Effect": "Allow", "Action": ["sts:AssumeRole", "sts:TagSession"],
                                        "Principal": {"AWS": "arn:aws:iam::123456789012:root"},
                                        "Condition": {"ArnLike": {"aws:PrincipalArn": ["arn:aws:iam::123456789012:role/a",
                                                                                       "arn:aws:iam::123456789012:role/b"]}}}]})
        change = {"actions": ["update"],
                  "before": {"emails": [{"value": "old@example.com"}], "trust": pb, "same": "x"},
                  "after": {"emails": [{"value": "new@example.com"}], "trust": pa, "same": "x"},
                  "after_unknown": {"tags_all": True},
                  "before_sensitive": {}, "after_sensitive": {"emails": [{"value": True}]}}
        line = sm.change_detail(change)
        self.assertIn("values: emails[0].value, trust", line)
        self.assertIn("known after apply: tags_all", line)
        self.assertIn("now sensitive: emails[0].value", line)
        self.assertIn("actions added: Allow sts:TagSession", line)
        self.assertIn("condition ArnLike aws:PrincipalArn: 1 -> 2 values", line)
        for value in ("example.com", "123456789012", "role/"):
            self.assertNotIn(value, line)

    def test_sensitivity_only(self):
        change = {"actions": ["update"], "before": {"a": "v"}, "after": {"a": "v"},
                  "before_sensitive": {"a": True}, "after_sensitive": {}}
        self.assertEqual(sm.change_detail(change), "no longer sensitive: a")

    def test_update_details_lists_updates_and_replaces_only(self):
        plan = {"resource_changes": [rc("a.c", ["create"]), rc("a.u", ["update"]),
                                     rc("a.r", ["delete", "create"]), rc("d.u", ["update"], mode="data")]}
        lines = sm.update_details(plan)
        self.assertEqual([x.split(": ")[1] for x in lines], ["a.u", "a.r"])


class RemoteUpdates(unittest.TestCase):
    def test_listed_updates_pass_and_nothing_else(self):
        s0 = sm.find(cfg(STEP0.replace("policy_address", 'remote_updates = ["m.u", "m.w[*]"]\npolicy_address')), "step0")
        self.assertEqual(sm.step_updates(s0, "remote"), ["m.u", "m.w[*]"])
        self.assertEqual(sm.step_updates(s0, "local"), [])
        allow, only = sm.step_rule(s0, "remote")
        ups = sm.step_updates(s0, "remote")
        ok = {"resource_changes": [rc("module.identity.aws_iam_role.step0[0]", ["create"]),
                                   rc("m.u", ["update"]), rc('m.w["k"]', ["update"])]}
        self.assertEqual(sm.plan_check(ok, allow, only, ups), [])
        bad = {"resource_changes": [rc("m.u", ["delete", "create"]), rc("m.x", ["update"]), rc("m.u2", ["update"])]}
        self.assertEqual(sorted(sm.plan_check(bad, allow, only, ups)), ["replace m.u", "update m.u2", "update m.x"])
        self.assertEqual(sm.plan_check(ok, allow, only), ["update m.u", 'update m.w["k"]'])


class StepRule(unittest.TestCase):
    def test_parts(self):
        s0 = sm.find(cfg(STEP0), "step0")
        self.assertEqual(sm.step_rule(s0, "remote"), ({"create"}, ["module.identity.aws_iam_role.step0[0]",
                                                                    "module.identity.aws_iam_role_policy.step0[0]"]))
        self.assertEqual(sm.step_rule(s0, "local"), ({"create", "import"}, []))
        self.assertEqual(sm.step_rule(s0, "policy"), ({"create"}, ["module.state.aws_s3_bucket_policy.state[0]"]))
        with self.assertRaises(sm.Bad):
            sm.step_rule(s0, "other")
        cleanup = STEP0.replace('id = "step0"\nkind = "step0"', 'id = "c"\nkind = "step0-cleanup"')
        cleanup = cleanup.replace('policy_address = "module.state.aws_s3_bucket_policy.state[0]"\n', "")
        c = sm.find(cfg(cleanup), "c")
        self.assertEqual(sm.step_rule(c, "remote")[0], {"delete"})
        with self.assertRaises(sm.Bad):
            sm.step_rule(c, "policy")
        with self.assertRaises(sm.Bad):
            sm.step_rule(sm.find(cfg(MOVE), "move-healthchecks"), "remote")

    def test_cli_needs_a_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "plan.json"
            p.write_text(json.dumps({"resource_changes": []}))
            self.assertEqual(quiet(sm.main, ["plan-check", "--plan", str(p)])[0], 2)


START = "2026-12-16T06:00:00Z"


def job(conclusion="success"):
    return {"name": "terraform / Apply AWS", "conclusion": conclusion, "started_at": START}


class HandoffCheck(unittest.TestCase):
    def entries(self):
        return sm.handoff_entries(cfg(HANDOFF), ["handoff-aws-smtp"])

    def check(self, job_, modified="2026-12-16T06:05:00+00:00", outputs=None, current=None):
        outputs = {"smtp_password": {"value": EXAMPLE_VALUE + "-new", "sensitive": True}} if outputs is None else outputs
        return quiet(sm.handoff_check, self.entries(), job_, lambda: sm.parse_time(modified), outputs,
                     lambda f, k: current)

    def test_pass(self):
        result, text = self.check(job(), current=EXAMPLE_VALUE)
        self.assertEqual(result, "pass")
        self.assertNotIn(EXAMPLE_VALUE, text)

    def test_a_new_key_passes(self):
        self.assertEqual(self.check(job(), current=None)[0], "pass")

    def test_no_apply_job_skips(self):
        self.assertEqual(self.check(None)[0], "skip")

    def test_stops(self):
        with self.assertRaisesRegex(sm.Stop, "ended failure"):
            self.check(job("failure"))
        with self.assertRaisesRegex(sm.Stop, "not newer"):
            self.check(job(), modified="2026-12-16T05:59:00+00:00")
        with self.assertRaisesRegex(sm.Stop, "no output smtp_password"):
            self.check(job(), outputs={})
        with self.assertRaises(sm.Stop) as e:
            self.check(job(), current=EXAMPLE_VALUE + "-new")
        self.assertIn("equals the value", str(e.exception))
        self.assertNotIn(EXAMPLE_VALUE, str(e.exception))

    def test_a_done_entry_stops(self):
        done = HANDOFF.replace('root = "prod/aws"\n', f'root = "prod/aws"\ndone = "{RUN_URL}"\n', 1)
        with self.assertRaises(sm.Stop):
            sm.handoff_entries(cfg(done), ["handoff-aws-smtp"])

    def test_value_text(self):
        self.assertEqual(sm.value_text("x"), "x")
        self.assertEqual(sm.value_text({"b": 1, "a": 2}), '{"a":2,"b":1}')


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class GitHubJob(unittest.TestCase):
    def test_find(self):
        jobs = {"jobs": [{"name": "terraform / Apply AWS"}, {"name": "terraform / Apply DNS"}]}
        opener = lambda req, timeout: FakeResponse(json.dumps(jobs).encode())
        self.assertEqual(sm.github_job("o/r", "1", "terraform / Apply AWS", "t", opener)["name"], "terraform / Apply AWS")
        self.assertIsNone(sm.github_job("o/r", "1", "terraform / Apply Other", "t", opener))

    def test_matrix_suffix_and_twins(self):
        jobs = {"jobs": [{"name": "Write admin (bootstrap/state)"}]}
        opener = lambda req, timeout: FakeResponse(json.dumps(jobs).encode())
        self.assertIsNotNone(sm.github_job("o/r", "1", "Write admin", "t", opener))
        jobs = {"jobs": [{"name": "Write admin"}, {"name": "Write admin (x)"}]}
        opener = lambda req, timeout: FakeResponse(json.dumps(jobs).encode())
        with self.assertRaises(sm.Bad):
            sm.github_job("o/r", "1", "Write admin", "t", opener)


FAKE_SOPS = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    log = os.environ["FAKE_SOPS_LOG"]
    with open(log, "a") as f:
        f.write(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read() if "--value-stdin" in sys.argv else None}) + "\\n")
    sys.exit(int(os.environ.get("FAKE_SOPS_EXIT", "0")))
''')


class HandoffWrite(unittest.TestCase):
    def test_set_and_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            sops = Path(tmp) / "sops"
            sops.write_text(FAKE_SOPS)
            sops.chmod(0o755)
            log = Path(tmp) / "log"
            os.environ["FAKE_SOPS_LOG"] = str(log)
            try:
                outputs = {"smtp_password": {"value": EXAMPLE_VALUE}}
                files, text = quiet(sm.handoff_write, sm.handoff_entries(cfg(HANDOFF), ["handoff-aws-smtp"]), outputs,
                                    str(sops), Path(tmp))
                calls = [json.loads(line) for line in log.read_text().splitlines()]
                self.assertEqual(calls[0]["argv"], ["set", "--value-stdin", "kubernetes/apps/example/secret.sops.yaml",
                                                    '["stringData"]["password"]'])
                self.assertEqual(json.loads(calls[0]["stdin"]), EXAMPLE_VALUE)
                self.assertEqual(calls[1]["argv"][0], "unset")
                self.assertEqual(len(files), 2)
                self.assertNotIn(EXAMPLE_VALUE, text)
                os.environ["FAKE_SOPS_EXIT"] = "1"
                with self.assertRaises(sm.Bad):
                    quiet(sm.handoff_write, sm.handoff_entries(cfg(HANDOFF), ["handoff-aws-smtp"]), outputs,
                          str(sops), Path(tmp))
            finally:
                os.environ.pop("FAKE_SOPS_LOG", None)
                os.environ.pop("FAKE_SOPS_EXIT", None)


class Record(unittest.TestCase):
    def repo(self, tmp, extra):
        repo = Path(tmp)
        (repo / ".github/ci").mkdir(parents=True)
        (repo / sm.CONFIG).write_text(CFG + extra)
        (repo / sm.DOMAINS).write_text(DOMAINS)
        return repo

    NOW = dt.datetime(2026, 12, 16, 7, 0, 0, tzinfo=dt.timezone.utc)

    def test_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo(tmp, MOVE)
            quiet(sm.record, "move-healthchecks", RUN_URL, "sv-example1", "a" * 64, repo, self.NOW)
            c = tomllib.loads((repo / sm.CONFIG).read_text())
            self.assertEqual(c["roots"]["prod/healthchecks"]["version_id"], "sv-example1")
            self.assertEqual(c["roots"]["prod/healthchecks"]["sha256"], "a" * 64)
            self.assertEqual(sm.find(c, "move-healthchecks")["done"], RUN_URL)
            d = tomllib.loads((repo / sm.DOMAINS).read_text())
            self.assertEqual(d["groups"]["terraform"]["healthchecks"]["backend"], "local")
            self.assertEqual(d["groups"]["terraform"]["identity"]["backend"], "move")
            (frag,) = (repo / ".changes/unreleased").iterdir()
            self.assertIn("move-healthchecks", frag.name)
            with self.assertRaises(sm.Stop):
                quiet(sm.record, "move-healthchecks", RUN_URL, "sv-example1", "a" * 64, repo, self.NOW)

    def test_aws_identity_becomes_state_admin(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo(tmp, MOVE_IDENTITY)
            quiet(sm.record, "move-identity", RUN_URL, "sv-example2", "b" * 64, repo, self.NOW)
            d = tomllib.loads((repo / sm.DOMAINS).read_text())
            self.assertEqual(d["groups"]["terraform"]["identity"]["backend"], "state-admin")

    def test_step0_and_handoffs(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo(tmp, STEP0 + HANDOFF)
            quiet(sm.record, "step0", RUN_URL, repo=repo, now=self.NOW)
            d = tomllib.loads((repo / sm.DOMAINS).read_text())
            self.assertEqual(d["groups"]["terraform"]["state"]["backend"], "state-admin")
            quiet(sm.record, "handoff-aws-smtp", RUN_URL, repo=repo, now=self.NOW)
            c = tomllib.loads((repo / sm.CONFIG).read_text())
            self.assertEqual(sm.find(c, "handoff-aws-smtp")["done"], RUN_URL)
            self.assertEqual(len(list((repo / ".changes/unreleased").iterdir())), 2)

    def test_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo(tmp, MOVE)
            for args in (("move-healthchecks", "not-a-url", "sv-example1", "a" * 64),
                         ("move-healthchecks", RUN_URL, "", ""),
                         ("nothing", RUN_URL, "", "")):
                with self.subTest(args=args), self.assertRaises(sm.Bad):
                    quiet(sm.record, *args, repo, self.NOW)


if __name__ == "__main__":
    unittest.main()
