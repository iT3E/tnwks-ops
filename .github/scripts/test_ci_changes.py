"""Tests for bin/ci-changes and .github/ci/domains.toml.

    python3 -m unittest discover -s .github/scripts -p 'test_ci_changes.py' -v
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader("ci_changes", str(ROOT / "bin/ci-changes"))
spec = importlib.util.spec_from_loader("ci_changes", loader)
ci_changes = importlib.util.module_from_spec(spec)
loader.exec_module(ci_changes)

CONFIG = tomllib.loads((ROOT / ".github/ci/domains.toml").read_text())
# The fields documented above [groups.terraform.*] in domains.toml.
TERRAFORM_FIELDS = {"title", "root", "runner", "backend", "plan_role", "apply_role", "owner_applied", "plan_gate", "prod_role", "plan_session_policy", "lock", "tf_vars", "enabled_var", "mask_sops", "drift", "paths"}
# The values of backend (effort 0018, task 2.13). local: terraform.yaml plans
# and applies the root. move: its state moves (state-move.yaml), and
# terraform.yaml skips it. state-admin: state-move.yaml applies it
# (bootstrap/aws-identity and bootstrap/state), and terraform.yaml skips it.
BACKENDS = {"local", "move", "state-admin"}


def check_terraform_spec(test, name, spec):
    """The fields of a root of [groups.terraform] and its backend."""
    for field in ("title", "root", "runner", "backend"):
        test.assertIn(field, spec, f"{name} has no {field}")
    test.assertIn(spec["backend"], BACKENDS, f"{name}: unknown backend")
    test.assertLessEqual(set(spec), TERRAFORM_FIELDS, f"{name}: unknown field")


def check_roles(test, name, spec):
    """Contract C2 of effort 0018: the plan role and the apply role that
    bootstrap/state makes for the root, by name. A root marked
    owner_applied = true (effort 0023) has the plan role only. Each other root
    needs both."""
    base = "tnwks-tf-" + spec["root"].replace("/", "-")
    test.assertEqual(spec.get("plan_role"), f"{base}-plan", name)
    roles = [spec["plan_role"]]
    if "owner_applied" in spec:
        test.assertIs(spec["owner_applied"], True, f"{name}: owner_applied is true or absent")
        test.assertNotIn("apply_role", spec, f"{name}: the owner applies it, so it has no apply role")
        # state-move.yaml applies the other backends.
        test.assertEqual(spec["backend"], "local", f"{name}: owner_applied is for backend local")
    else:
        test.assertEqual(spec.get("apply_role"), f"{base}-apply", name)
        roles.append(spec["apply_role"])
    for role in roles:
        test.assertRegex(role, r"^[A-Za-z0-9+=,.@_-]{1,64}$", name)


def state_ci_roots():
    """root -> the text of its entry in ci_roots of bootstrap/state."""
    text = (ROOT / "infrastructure/terraform/environments/bootstrap/state/main.tf").read_text()
    entries = text[text.index("  ci_roots = {"):]
    return dict(re.findall(r'^    "([a-z0-9/-]+)" *= \{(\}|.*?^    \})', entries, re.M | re.S))


# Labels homelab-wsl's ops runner carries: terraform.yaml's drift job runs
# there, beside the Pushgateway it reports to.
DRIFT_RUNNERS = {"tnwks-ops-runner", "tnwks-ops-homelab-wsl"}


def on(files):
    out = ci_changes.evaluate(CONFIG, files)
    return {k for k, v in out.items() if v is True}, {k: [m["name"] for m in v] for k, v in out.items() if isinstance(v, list)}


class Glob(unittest.TestCase):
    def match(self, pattern, path):
        return bool(ci_changes.glob_regex(pattern).match(path))

    def test_double_star_crosses_segments(self):
        self.assertTrue(self.match("kubernetes/**", "kubernetes/apps/a/b.yaml"))
        self.assertTrue(self.match(".github/**", ".github/x"))
        self.assertFalse(self.match("kubernetes/**", "kubernetesx/a"))

    def test_single_star_stays_in_segment(self):
        self.assertTrue(self.match("infrastructure/ansible/scripts/*monitoring*.py", "infrastructure/ansible/scripts/test-monitoring-check-mode.py"))
        self.assertFalse(self.match("infrastructure/ansible/scripts/*monitoring*.py", "infrastructure/ansible/scripts/sub/monitoring.py"))
        self.assertTrue(self.match(".github/scripts/dependency-compatibility*", ".github/scripts/dependency-compatibility.py"))

    def test_leading_double_star_dir(self):
        self.assertTrue(self.match("**/*.py", "a.py"))
        self.assertTrue(self.match("**/*.py", "a/b/c.py"))

    def test_literal_dots_and_exact(self):
        self.assertTrue(self.match("bin/ci-changes", "bin/ci-changes"))
        self.assertFalse(self.match("bin/ci-changes", "bin/ci-changes.bak"))
        self.assertFalse(self.match(".github/zizmor.yml", ".github/zizmorXyml"))


class Domains(unittest.TestCase):
    def test_media_bump_is_kubernetes_observability_contracts_and_outside_sources_only(self):
        domains, groups = on(["kubernetes/apps/media/sonarr/app/helmrelease.yaml"])
        self.assertEqual(domains, {"kubernetes", "observability", "outside_sources"})
        self.assertEqual(groups["terraform"], [])

    def test_manifest_change_skips_the_long_tests(self):
        for path in ["kubernetes/apps/media/sonarr/app/helmrelease.yaml",
                     "kubernetes/apps/monitoring/grafana/app/helmrelease.yaml",
                     "talos/wsl-02/patches/audit-policy.yaml"]:
            domains, _ = on([path])
            self.assertIn("observability", domains, path)
            self.assertNotIn("observability_long_tests", domains, path)

    def test_what_the_long_tests_read_runs_them(self):
        for path in ["observability/generated/rule-tests.yaml",
                     "observability/rules.py",
                     "observability/rule_tests.py",
                     "observability/versions.py",
                     "security/generated/rules-for-test.yaml",
                     "security/registry/systems.yaml",
                     "security/tests/test_host_check_windows.py",
                     "infrastructure/ansible/roles/windows_host_check/files/Invoke-TnwksHostCheck.ps1",
                     "infrastructure/ansible/roles/windows_wsl_maintenance/templates/wsl-service.xml.j2",
                     ".github/workflows/observability.yaml"]:
            domains, _ = on([path])
            self.assertLessEqual({"observability", "observability_long_tests"}, domains, path)

    def test_a_tier_runs_only_with_its_domain(self):
        """The jobs of a tier are in the workflow of the observability domain:
        a path of a tier that is no path of the domain would run nothing."""
        parent = CONFIG["domains"]["observability"]["paths"]
        for tier in ("observability_long_tests", "observability_rehearsals"):
            for pattern in CONFIG["domains"][tier]["paths"]:
                # The same glob, or below a `dir/**` of the domain.
                covered = any(pattern == p or (p.endswith("/**") and pattern.startswith(p[:-2])) for p in parent)
                self.assertTrue(covered, f"{tier}: {pattern} is no path of observability")

    def test_monitoring_change_runs_rehearsals(self):
        domains, _ = on(["kubernetes/apps/monitoring/grafana/app/helmrelease.yaml"])
        self.assertIn("observability_rehearsals", domains)

    def test_a_file_that_can_name_a_source_runs_the_inventory_check(self):
        for path in ["Taskfile.yml",
                     ".pre-commit-config.yaml",
                     ".github/workflows/actionlint.yaml",
                     "infrastructure/ansible/requirements.yml",
                     "infrastructure/outside-sources/inventory.yaml",
                     "infrastructure/terraform/environments/prod/unifi/.terraform.lock.hcl",
                     "kubernetes/flux/meta/helm/cilium.yaml",
                     "talos/ms-01/controlplane.yaml"]:
            domains, _ = on([path])
            self.assertIn("outside_sources", domains, path)

    def test_the_inventory_runs_its_tests(self):
        domains, _ = on(["infrastructure/outside-sources/inventory.yaml"])
        self.assertEqual(domains, {"outside_sources", "workflows"})

    def test_home_assistant(self):
        domains, _ = on(["kubernetes/apps/home-automation/home-assistant/app/config/automations.yaml"])
        self.assertEqual(domains, {"kubernetes", "observability", "home_assistant", "outside_sources"})

    def test_talos_patch_runs_ansible(self):
        domains, _ = on(["talos/wsl/patches/talos-api-access.yaml"])
        self.assertEqual(domains, {"ansible", "outside_sources"})

    def test_audit_policy_runs_its_rule_tests(self):
        domains, _ = on(["talos/wsl-02/patches/audit-policy.yaml"])
        self.assertEqual(domains, {"ansible", "observability", "outside_sources"})

    def test_docs_only_runs_nothing(self):
        domains, groups = on(["docs/operations/ci.md", "README.md", ".changes/unreleased/x.yaml"])
        self.assertEqual(domains, set())
        self.assertTrue(all(v == [] for v in groups.values()))

    def test_terraform_group_lists_changed_roots(self):
        _, groups = on([
            "infrastructure/terraform/modules/aws/cognito.tf",
            "infrastructure/terraform/environments/prod/unifi/main.tf",
        ])
        self.assertEqual(groups["terraform"], ["aws", "unifi"])

    def test_tfc_actions_plan_no_root(self):
        """No root runs in Terraform Cloud (effort 0018)."""
        _, groups = on([".github/actions/tfc-speculative-plan/action.yml", ".github/actions/tfc-apply/action.yml"])
        self.assertEqual(groups["terraform"], [])

    def test_terraform_workflow_plans_every_root(self):
        """Each root that terraform.yaml runs (backend local). A root with
        backend move or state-admin runs only in state-move.yaml."""
        _, groups = on([".github/workflows/terraform.yaml"])
        terraform = CONFIG["groups"]["terraform"]
        local = [n for n, s in terraform.items() if s["backend"] == "local"]
        # A root in its move keeps its paths; terraform.yaml skips it by its
        # backend ("Skipped: <root>, backend move").
        moving = [n for n, s in terraform.items()
                  if s["backend"] == "move" and ".github/workflows/terraform.yaml" in s["paths"]]
        self.assertEqual(groups["terraform"], sorted(local + moving))

    def test_bootstrap_roots_run_only_in_the_state_move(self):
        """Effort 0018 (Design Doc 4.1.13): bootstrap/state and
        bootstrap/aws-identity are members with backend move, so
        terraform.yaml runs no Terraform step of theirs, and the state-move
        workflow finds them. Their roles follow contract C2."""
        members = {s["root"]: (n, s) for n, s in CONFIG["groups"]["terraform"].items()}
        for root in ("bootstrap/state", "bootstrap/aws-identity"):
            name, spec = members[root]
            self.assertIn(spec["backend"], ("move", "state-admin"), root)
            role = "tnwks-tf-" + root.replace("/", "-")
            self.assertEqual((spec["plan_role"], spec["apply_role"]), (role + "-plan", role + "-apply"), root)
            self.assertNotIn(".github/workflows/terraform.yaml", spec["paths"], root)
            for key in ("mask_sops", "drift", "lock", "tf_vars", "enabled_var", "prod_role"):
                self.assertNotIn(key, spec, f"{root}: {key} is for terraform.yaml")
        self.assertEqual(on(["infrastructure/terraform/modules/aws-state/s3_state.tf"])[1]["terraform"],
                         [members["bootstrap/state"][0]])

    def test_group_members_carry_their_fields(self):
        out = ci_changes.evaluate(CONFIG, ["infrastructure/terraform/modules/mikrotik/main.tf"])
        (member,) = out["terraform"]
        self.assertEqual(member["name"], "mikrotik")
        self.assertEqual(member["runner"], "tnwks-ops-runner")
        self.assertEqual(member["lock"], "mikrotik-terraform")
        self.assertNotIn("paths", member)
        for name, spec in CONFIG["groups"]["terraform"].items():
            check_terraform_spec(self, name, spec)

    def test_backend_values(self):
        """Effort 0018, task 2.13: a root takes backend = "move" for its move
        and "state-admin" after it (aws-identity, bootstrap/state). Each other
        value is refused."""
        name, spec = next(iter(CONFIG["groups"]["terraform"].items()))
        for value in sorted(BACKENDS):
            check_terraform_spec(self, name, {**spec, "backend": value})
        for value in ("remote", "cloud", "s3", "", "Local"):
            with self.assertRaises(AssertionError, msg=value):
                check_terraform_spec(self, name, {**spec, "backend": value})

    def test_enabled_var_is_a_settable_name(self):
        """GitHub rejects a variable whose name starts with GITHUB_ (HTTP 422),
        so a root gated on one could never be turned on."""
        for name, spec in CONFIG["groups"]["terraform"].items():
            var = spec.get("enabled_var")
            if var is None:
                continue
            self.assertRegex(var, r"^[A-Z_][A-Z0-9_]*$", name)
            self.assertFalse(var.startswith("GITHUB_"), f"{name}: {var} is a reserved name")

    def test_plan_gate_on_each_root(self):
        """Effort 0018: each root runs the plan gate until its rebuild is
        done, so a plan of an empty state key fails instead of applying
        copies (a change of terraform.yaml applies every root). The change
        that ends the gate of a root adds the root to done."""
        done = set()
        for name, spec in CONFIG["groups"]["terraform"].items():
            if spec["backend"] != "local":
                # terraform.yaml runs no Terraform step of the root: the
                # state-move workflow checks its plans (state-move.py).
                continue
            if name not in done:
                self.assertIs(spec.get("plan_gate"), True, f"{name}: no plan_gate")
            if "plan_gate" in spec:
                self.assertIsInstance(spec["plan_gate"], bool, name)
            if spec.get("plan_gate"):
                # A change of the gate plans the root.
                self.assertTrue(ci_changes.matches([".github/scripts/terraform-plan-gate.py"], spec["paths"]), name)

    def test_state_compare_runs_its_tests(self):
        """bin/terraform-state-compare is tested in actionlint.yaml, which
        runs when the workflows domain is on."""
        self.assertIn("workflows", on(["bin/terraform-state-compare"])[0])

    def test_no_replace_list_here(self):
        """Contract C4: a rotation change carries its -replace addresses in the
        replace key of its root's plan-gate.toml. A list here would make each
        plan of the root replace on main, the move plan included."""
        for name, spec in CONFIG["groups"]["terraform"].items():
            self.assertNotIn("replace", spec, name)

    def test_roles(self):
        """Contract C2 of effort 0018: each root has the plan role and the
        apply role that bootstrap/state makes for it, by name (never an
        ARN): tnwks-tf-<root, / as ->-plan and -apply. A root that the owner
        applies has the plan role only (check_roles)."""
        for name, spec in CONFIG["groups"]["terraform"].items():
            check_roles(self, name, spec)

    def test_only_a_marked_root_has_no_apply_role(self):
        """Effort 0023: a root without an apply role is accepted only with
        owner_applied = true, and each root without the mark needs both."""
        both = {"root": "prod/example", "backend": "local",
                "plan_role": "tnwks-tf-prod-example-plan", "apply_role": "tnwks-tf-prod-example-apply"}
        plan_only = {k: v for k, v in both.items() if k != "apply_role"}
        check_roles(self, "both", both)
        check_roles(self, "marked", {**plan_only, "owner_applied": True})
        refused = {
            "no apply role and no mark": plan_only,
            "no plan role": {k: v for k, v in both.items() if k != "plan_role"},
            "marked, with an apply role": {**both, "owner_applied": True},
            "marked, with no plan role": {"root": "prod/example", "backend": "local", "owner_applied": True},
            "the mark is false": {**plan_only, "owner_applied": False},
            "the mark is false, with both roles": {**both, "owner_applied": False},
            "the mark is a string": {**plan_only, "owner_applied": "true"},
            "marked, applied in the state move": {**plan_only, "owner_applied": True, "backend": "state-admin"},
            "the plan role of another root": {**plan_only, "owner_applied": True, "plan_role": "tnwks-tf-prod-aws-plan"},
        }
        for why, spec in refused.items():
            with self.subTest(why), self.assertRaises(AssertionError):
                check_roles(self, why, spec)

    def test_the_state_root_makes_the_same_roles(self):
        """bootstrap/state marks the same roots as owner_applied, so it makes an
        apply role for each other root and for no marked one."""
        made = state_ci_roots()
        self.assertGreaterEqual(len(made), 8)
        for name, spec in CONFIG["groups"]["terraform"].items():
            self.assertIn(spec["root"], made, name)
            marked = re.search(r"^ +owner_applied += true$", made[spec["root"]], re.M) is not None
            self.assertEqual(marked, spec.get("owner_applied") is True, name)

    def test_prod_role(self):
        """Contract C8: the second session, by role name, only on a
        GitHub-hosted runner (the profiles are written to the runner's home),
        and a plan session policy that allows only sts:AssumeRole."""
        import json
        for name, spec in CONFIG["groups"]["terraform"].items():
            if "prod_role" not in spec:
                self.assertNotIn("plan_session_policy", spec, name)
                continue
            self.assertRegex(spec["prod_role"], r"^[A-Za-z0-9+=,.@_-]{1,64}$", name)
            self.assertTrue(spec["runner"].startswith("ubuntu-"), f"{name}: profiles on a self-hosted runner")
            policy = json.loads(spec["plan_session_policy"])
            actions = {a for st in policy["Statement"] for a in ([st["Action"]] if isinstance(st["Action"], str) else st["Action"])}
            self.assertEqual(actions, {"sts:AssumeRole"}, name)
            self.assertTrue(all(st["Effect"] == "Allow" for st in policy["Statement"]), name)
            self.assertNotRegex(spec["plan_session_policy"], r"[0-9]{12}", f"{name}: an account number")
        self.assertEqual(CONFIG["groups"]["terraform"]["aws"]["prod_role"], "tnwks-org-init-role")

    def test_mask_sops(self):
        """terraform.yaml masks these before Terraform (.github/scripts/sops-mask.py)."""
        for name, spec in CONFIG["groups"]["terraform"].items():
            if "mask_sops" not in spec:
                continue
            files = spec["mask_sops"]
            # A root keeps its masks through its move, when terraform.yaml
            # skips it, and runs them again with backend = "local".
            self.assertIn(spec["backend"], {"local", "move"}, f"{name}: mask_sops runs only for local roots")
            self.assertIsInstance(files, list, name)
            self.assertTrue(files, f"{name}: empty mask_sops")
            for f in files:
                self.assertIsInstance(f, str, name)
                self.assertTrue(f.endswith(".sops.yaml"), f"{name}: {f}")
                self.assertNotIn("..", Path(f).parts, f"{name}: {f}")
                self.assertFalse(f.startswith("/"), f"{name}: {f}")
                # A change to the file plans the root.
                full = f"infrastructure/terraform/environments/{spec['root']}/{f}"
                self.assertTrue(ci_changes.matches([full], spec["paths"]), f"{name}: {f} not in its paths")
            self.assertTrue(ci_changes.matches([".github/scripts/sops-mask.py"], spec["paths"]), name)

    def test_drift(self):
        """terraform.yaml's drift job: the action (local backend), the root's
        lock as its concurrency group, homelab-wsl's ops runner."""
        for name, spec in CONFIG["groups"]["terraform"].items():
            if "drift" not in spec:
                continue
            self.assertIsInstance(spec["drift"], bool, name)
            if not spec["drift"]:
                continue
            self.assertEqual(spec["backend"], "local", f"{name}: drift runs only for local roots")
            self.assertTrue(spec.get("lock"), f"{name}: drift needs a lock")
            self.assertIn(spec["runner"], DRIFT_RUNNERS, f"{name}: homelab-wsl's ops runner can't stand in for {spec['runner']}")

    def test_no_drift_until_the_rebuild(self):
        """Effort 0018, task 2.7: no root has drift on until task 7.1 puts
        it back, root by root, after its second plan shows no changes. The
        change that puts a root back adds it to back."""
        back = {"cloudflare", "github", "healthchecks", "mikrotik", "unifi"}
        for name, spec in CONFIG["groups"]["terraform"].items():
            if name not in back:
                self.assertIsNot(spec.get("drift"), True, f"{name}: drift is on")
        for name in back:
            self.assertIs(CONFIG["groups"]["terraform"][name].get("drift"), True, name)

    def test_drift_field_reaches_the_matrix(self):
        out = ci_changes.evaluate(CONFIG, None)
        drift = sorted(m["name"] for m in out["terraform"] if m.get("drift") is True)
        github = next(m for m in out["terraform"] if m["name"] == "github")
        self.assertIs(github["drift"], True)
        self.assertEqual(drift, sorted(n for n, s in CONFIG["groups"]["terraform"].items() if s.get("drift")))

    def test_roots_with_import_ids_from_sops_mask_them(self):
        """Effort 0018: an import error quotes its ID, so a root whose import
        IDs come from SOPS masks that file. prod/unifi: the AP MACs and the
        SSID."""
        self.assertEqual(CONFIG["groups"]["terraform"]["unifi"].get("mask_sops"), ["secrets.sops.yaml"])

    def test_aws_plans_for_its_own_modules(self):
        """prod/aws plans for modules/aws and the 3 modules it calls, and not
        for modules/aws/identity, which is the module of bootstrap/aws-identity
        alone (effort 0018: a member with backend move)."""
        self.assertEqual(on(["infrastructure/terraform/modules/aws/identity/main.tf"])[1]["terraform"], ["identity"])
        for f in (
            "infrastructure/terraform/modules/aws/cognito.tf",
            "infrastructure/terraform/modules/aws/billing/reader.tf",
            "infrastructure/terraform/modules/aws/photo-archive/main.tf",
            "infrastructure/terraform/modules/aws/security/main.tf",
        ):
            self.assertEqual(on([f])[1]["terraform"], ["aws"], f)

    def test_source_copies_plans_and_only_the_owner_applies_it(self):
        """Effort 0023: the bucket root plans for its own module, with the
        session of the prod account as its provider login, and has no apply
        role."""
        for f in ("environments/prod/source-copies/main.tf", "modules/aws/source-copies/s3_copies.tf"):
            self.assertEqual(on(["infrastructure/terraform/" + f])[1]["terraform"], ["source-copies"], f)
        spec = CONFIG["groups"]["terraform"]["source-copies"]
        self.assertIs(spec["owner_applied"], True)
        self.assertEqual(spec["prod_role"], "tnwks-org-init-role")
        self.assertEqual(spec["tf_vars"], "TF_VAR_prod_profile=tnwks-prod")

    def test_github_masks_its_sops_files(self):
        self.assertEqual(
            set(CONFIG["groups"]["terraform"]["github"]["mask_sops"]),
            {"repositories.sops.yaml", "secrets.sops.yaml", "tnwks-ops.sops.yaml"},
        )

    def test_ignore_always_for_deploy(self):
        out = ci_changes.evaluate(CONFIG, [".github/workflows/ci.yaml"], ignore_always=True)
        self.assertEqual(out["terraform"], [])
        self.assertFalse(out["kubernetes"])

    def test_ci_change_turns_everything_on(self):
        for path in [".github/ci/domains.toml", ".github/workflows/ci.yaml", "bin/ci-changes"]:
            domains, groups = on([path])
            self.assertEqual(domains, set(CONFIG["domains"]), path)
            self.assertEqual(groups["terraform"], sorted(CONFIG["groups"]["terraform"]), path)

    def test_no_file_list_means_everything(self):
        domains, groups = on(None)
        self.assertEqual(domains, set(CONFIG["domains"]))
        self.assertEqual(len(groups["terraform"]), len(CONFIG["groups"]["terraform"]))


class Output(unittest.TestCase):
    def test_render_is_github_output_lines(self):
        out = ci_changes.evaluate(CONFIG, ["infrastructure/ansible/site.yml"])
        lines = ci_changes.render(out, ["infrastructure/ansible/site.yml"])
        self.assertIn("files=1", lines)
        self.assertIn("ansible=true", lines)
        self.assertIn("kubernetes=false", lines)
        self.assertIn('terraform=[]', lines)
        for line in lines:
            key, _, value = line.partition("=")
            self.assertRegex(key, r"^[a-z_]+$")
            self.assertNotIn("\n", value)

    def test_missing_base_means_everything(self):
        self.assertIsNone(ci_changes.changed_files("0" * 40, "HEAD"))
        self.assertIsNone(ci_changes.changed_files(None, "HEAD"))
        self.assertIsNone(ci_changes.changed_files("not-a-commit", "HEAD"))


if __name__ == "__main__":
    unittest.main()


# Test selection (docs/operations/ci.md, "Test selection"): bin/ci-changes
# --select and bin/ci-test-deps, which makes and checks the maps.
deps_loader = importlib.machinery.SourceFileLoader("ci_test_deps", str(ROOT / "bin/ci-test-deps"))
deps_spec = importlib.util.spec_from_loader("ci_test_deps", deps_loader)
ci_test_deps = importlib.util.module_from_spec(deps_spec)
deps_loader.exec_module(ci_test_deps)

SPEC = {"domain": "observability", "tests": "observability/tests/test_*.py",
        "map": "test-deps/observability.json", "always": ["observability/uv.lock"]}
MAP = {"tests": {
    "observability/tests/test_a.py": ["kubernetes/apps/ai/litellm/app/**", "observability/tests/test_a.py"],
    "observability/tests/test_b.py": ["kubernetes/apps/ai/agents/*", "observability/tests/test_b.py"],
}}


class TestSelection(unittest.TestCase):
    def test_a_changed_file_chooses_the_tests_whose_entry_matches_it(self):
        got = ci_changes.select_tests(SPEC, ["kubernetes/apps/ai/litellm/app/configmap.yaml"], MAP)
        self.assertEqual(got, ["observability/tests/test_a.py"])

    def test_a_file_no_entry_matches_chooses_no_test(self):
        self.assertEqual(ci_changes.select_tests(SPEC, ["docs/apps/litellm.md"], MAP), [])

    def test_a_new_test_file_runs(self):
        got = ci_changes.select_tests(SPEC, ["observability/tests/test_new.py"], MAP)
        self.assertEqual(got, ["observability/tests/test_new.py"])

    def test_a_test_file_with_no_entry_runs_on_every_change(self):
        tree = ["docs/x.md", "observability/tests/test_a.py", "observability/tests/test_late.py"]
        got = ci_changes.select_tests(SPEC, ["docs/apps/litellm.md"], MAP, tree)
        self.assertEqual(got, ["observability/tests/test_late.py"])

    def test_the_files_of_the_head_are_read_and_a_bad_head_is_none(self):
        self.assertIn("bin/ci-changes", ci_changes.head_files("HEAD"))
        self.assertIsNone(ci_changes.head_files("no-such-commit"))

    def test_no_map_or_an_always_file_runs_everything(self):
        self.assertEqual(ci_changes.select_tests(SPEC, ["x"], None), "all")
        self.assertEqual(ci_changes.select_tests(SPEC, ["observability/uv.lock"], MAP), "all")

    def test_without_select_or_with_the_domain_off_there_is_no_list(self):
        files = ["kubernetes/apps/ai/litellm/app/configmap.yaml"]
        self.assertEqual(ci_changes.evaluate(CONFIG, files)["observability_tests"], "all")
        self.assertEqual(ci_changes.evaluate(CONFIG, ["docs/x.md"], select=True)["observability_tests"], [])
        self.assertEqual(ci_changes.evaluate(CONFIG, None, select=True)["observability_tests"], "all")

    def test_each_selection_names_a_domain_a_test_glob_and_a_map_in_the_config_folder(self):
        for name, spec in CONFIG["selections"].items():
            self.assertIn(spec["domain"], CONFIG["domains"], name)
            self.assertLessEqual(set(spec), {"domain", "tests", "map", "always"}, name)
            self.assertFalse(Path(spec["map"]).is_absolute(), name)
            if (ROOT / ".github/ci" / spec["map"]).exists():
                tests = json.loads((ROOT / ".github/ci" / spec["map"]).read_text())["tests"]
                self.assertTrue(all(ci_changes.glob_regex(spec["tests"]).match(t) for t in tests), name)


class TestDepsMap(unittest.TestCase):
    CHILDREN = ci_test_deps.repo_dirs(["k/a/x.yaml", "k/a/b/y.yaml", "k/c/z.yaml", "o/t.py", "r.md"])

    def globs(self, files=(), dirs=(), trees=()):
        return ci_test_deps.patterns(set(files), set(dirs), set(trees), self.CHILDREN)

    def test_a_walk_is_a_double_star_and_covers_what_it_read(self):
        self.assertEqual(self.globs(files=["k/a/x.yaml"], dirs=["k/a", "k/a/b"]), ["k/a/**"])

    def test_a_directory_listed_alone_is_one_star(self):
        self.assertEqual(self.globs(files=["k/a/x.yaml", "o/t.py"], dirs=["k/a"]), ["k/a/*", "o/t.py"])

    def test_a_directory_a_command_used_is_a_double_star(self):
        self.assertEqual(self.globs(files=["k/a/b/y.yaml"], trees=["k/a"]), ["k/a/**"])

    def test_a_walk_of_the_root_is_everything(self):
        self.assertEqual(self.globs(files=["r.md"], dirs=["", "k", "k/a", "k/a/b", "k/c", "o"]), ["**"])

    def test_check_finds_what_the_entry_does_not_cover(self):
        entry = ["k/a/*", "o/t.py"]
        self.assertEqual(ci_test_deps.uncovered(entry, ["k/a/*", "k/a/x.yaml", "o/t.py"]), [])
        self.assertEqual(ci_test_deps.uncovered(entry, ["k/a/**", "k/c/z.yaml"]), ["k/a/**", "k/c/z.yaml"])
        self.assertEqual(ci_test_deps.uncovered(["k/**"], ["k/a/**", "k/c/*"]), [])

    def test_a_test_that_opens_most_of_a_folder_follows_the_folder(self):
        many = [f"k/{i}.yaml" for i in range(ci_test_deps.TREE_FILES + 1)]
        self.assertEqual(ci_test_deps.widen(["d/a.md", "k/z/*", *many]), ["d/a.md", "k/**"])
        self.assertEqual(ci_test_deps.widen(sorted(many[1:])), sorted(many[1:]))
        self.assertEqual(ci_test_deps.uncovered(["k/**"], ["k/new/app.yaml"]), [])

    def test_an_entry_has_the_helper_modules_a_test_imports_at_any_depth(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "test_x.py").write_text("import helper_a\nimport os\n")
            (folder / "helper_a.py").write_text("from helper_b import f\n")
            (folder / "helper_b.py").write_text("def f():\n    import json\n")
            got = {p.name for p in ci_test_deps.closure(folder / "test_x.py", folder)}
            self.assertEqual(got, {"helper_a.py", "helper_b.py"})
