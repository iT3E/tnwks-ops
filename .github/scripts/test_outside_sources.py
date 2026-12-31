"""Tests for outside-sources.py and infrastructure/outside-sources/inventory.yaml.

    python3 -m unittest discover -s .github/scripts -p 'test_outside_sources.py' -v
"""
from __future__ import annotations

import copy
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/scripts/outside-sources.py"
spec = importlib.util.spec_from_file_location("outside_sources", SCRIPT)
sources = importlib.util.module_from_spec(spec)
sys.modules["outside_sources"] = sources
spec.loader.exec_module(sources)

INVENTORY = sources.load(ROOT / sources.INVENTORY)

# The 13 classes of Appendix A.3 of the decision brief of effort 0023, each
# with text as a file of this repository holds it: path, text, the address that
# the check must find, and its method of copy.
MUST_FIND = {
    "repos": [
        ("kubernetes/clusters/wsl/flux-system/gotk-sync.yaml", "  url: ssh://git@github.com/iT3E/tnwks-ops\n", "github.com/iT3E/tnwks-ops", "git-bundle"),
        (".taskfiles/MikrotikTasks.yml", "      - git clone git@github.com:iT3E/vyos-config.git\n", "github.com/iT3E/vyos-config", "git-bundle"),
        ("kubernetes/apps/a/helmrelease.yaml", '    githubConfigUrl: "https://github.com/iT3E/tnwks-coe"\n', "github.com/iT3E/tnwks-coe", "git-bundle"),
    ],
    "ghcr-images": [
        ("kubernetes/apps/a/deployment.yaml", "          image: ghcr.io/it3e/tnwks-git-gate:1.2.3@sha256:0a1b\n", "ghcr.io/it3e/tnwks-git-gate", "image"),
        ("kubernetes/apps/a/helmrelease.yaml", "        repository: ghcr.io/mealie-recipes/mealie\n        tag: v1\n", "ghcr.io/mealie-recipes/mealie", "image"),
        ("kubernetes/apps/a/helmrelease.yaml", "      image:\n        registry: ghcr.io\n        # the port is above 1024\n        repository: nginxinc/nginx-unprivileged\n        tag: 1\n", "ghcr.io/nginxinc/nginx-unprivileged", "image"),
        ("kubernetes/apps/a/helmrelease.yaml", "      image:\n        repository: nginxinc/nginx-unprivileged\n        registry: ghcr.io\n", "ghcr.io/nginxinc/nginx-unprivileged", "image"),
    ],
    "ghcr-charts": [
        ("kubernetes/flux/meta/helm/a.yaml", "kind: HelmRepository\nspec:\n  type: oci\n  url: oci://ghcr.io/bjw-s/helm\n", "oci://ghcr.io/bjw-s/helm", "oci-chart"),
        ("kubernetes/flux/meta/helm/a.yaml", "  url: oci://ghcr.io/prometheus-community/charts/\n", "oci://ghcr.io/prometheus-community/charts", "oci-chart"),
    ],
    "pages-charts": [
        ("kubernetes/flux/meta/helm/a.yaml", "  url: https://stakater.github.io/stakater-charts\n", "stakater.github.io/stakater-charts", "http-chart"),
        ("infrastructure/ansible/playbooks/a.yml", "    repo_url: https://flannel-io.github.io/flannel/\n", "flannel-io.github.io/flannel", "http-chart"),
        ("kubernetes/flux/meta/helm/a.yaml", "---\nkind: HelmRepository\nspec:\n  interval: 1h\n  url: https://helm.cilium.io\n", "helm.cilium.io", "http-chart"),
        ("kubernetes/flux/meta/helm/a.yaml", "---\nkind: HelmRepository\nspec:\n  url: https://hajimari.io\n", "hajimari.io", "http-chart"),
        ("kubernetes/flux/meta/helm/a.yaml", "---\nkind: HelmRepository\nspec:\n  url: https://k8s-at-home.com/charts/\n", "k8s-at-home.com/charts", "http-chart"),
    ],
    "terraform-providers": [
        ("infrastructure/terraform/environments/prod/a/.terraform.lock.hcl", 'provider "registry.terraform.io/carlpett/sops" {\n', "registry.terraform.io/carlpett/sops", "provider-mirror"),
        ("infrastructure/terraform/environments/prod/a/versions.tf", 'terraform {\n  required_providers {\n    restapi = {\n      source  = "Mastercard/restapi"\n    }\n  }\n}\n', "registry.terraform.io/mastercard/restapi", "provider-mirror"),
        ("infrastructure/terraform/environments/prod/a/versions.tf", 'terraform {\n  required_providers {\n    github = { source = "integrations/github", version = "1" }\n  }\n}\n', "registry.terraform.io/integrations/github", "provider-mirror"),
        ("infrastructure/terraform/modules/aws/identity/iam_roles.tf", 'module "a" {\n  source  = "terraform-aws-modules/iam/aws//modules/iam-role"\n  version = "~> 6.0"\n}\n', "registry.terraform.io/terraform-aws-modules/iam/aws", "module-source"),
        ("infrastructure/terraform/modules/aws/identity/kms.tf", 'module "a" {\n  source  = "terraform-aws-modules/kms/aws"\n  version = "~> 4.0"\n}\n', "registry.terraform.io/terraform-aws-modules/kms/aws", "module-source"),
    ],
    "rebuild-tools": [
        ("infrastructure/ansible/roles/a/defaults/main.yml", "  url: https://github.com/siderolabs/talos/releases/download/v1.14.5/talosctl-linux-amd64\n", "github.com/siderolabs/talos/releases/download/v1.14.5/talosctl-linux-amd64", "file"),
        ("infrastructure/ansible/roles/a/defaults/main.yml", '  url: "https://github.com/getsops/sops/releases/download/{{ sops_version }}/sops"\n', "github.com/getsops/sops/releases/download/{{ sops_version }}/sops", "file"),
        (".github/workflows/a.yaml", '          curl -o a "https://github.com/FiloSottile/age/releases/download/@{AGE_VERSION}/age.tar.gz"\n', "github.com/FiloSottile/age/releases/download/@{AGE_VERSION}/age.tar.gz", "file"),
        ("Taskfile.yml", "      - brew install {{.DEPS}}\n      DEPS: >-\n        age\n        go-task/tap/go-task\n", "github.com/go-task/homebrew-tap", "file"),
        ("bin/photo-archive-restore", 'URL = f"https://github.com/simulot/immich-go/releases/download/v{IMMICH_GO_VERSION}/{IMMICH_GO_ASSET}"\n', "github.com/simulot/immich-go/releases/download/v{IMMICH_GO_VERSION}/{IMMICH_GO_ASSET}", "file"),
    ],
    "node-images": [
        ("talos/ms-01/controlplane.yaml", "    image: ghcr.io/siderolabs/installer:v1.14.5\n", "ghcr.io/siderolabs/installer", "image"),
        ("talos/ms-01/controlplane.yaml", "    image: ghcr.io/siderolabs/kubelet:v1.36.0\n", "ghcr.io/siderolabs/kubelet", "image"),
        ("infrastructure/ansible/a.yml", "    talos_image: 'ghcr.io/siderolabs/talos:{{ talos_version }}'\n", "ghcr.io/siderolabs/talos", "image"),
    ],
    "other-flux-sources": [
        ("kubernetes/flux/meta/git/a.yaml", "kind: GitRepository\nspec:\n  url: https://github.com/rancher/local-path-provisioner\n", "github.com/rancher/local-path-provisioner", "git-bundle"),
        ("kubernetes/apps/a/gitrepository.yaml", "  url: https://github.com/kubernetes-sigs/agent-sandbox.git\n", "github.com/kubernetes-sigs/agent-sandbox", "git-bundle"),
        ("kubernetes/apps/a/ocirepository.yaml", "  url: oci://ghcr.io/home-operations/charts/kopiur\n", "oci://ghcr.io/home-operations/charts/kopiur", "oci-chart"),
        ("kubernetes/apps/a/ocirepository.yaml", "  url: oci://ghcr.io/nvidia/openshell/helm-chart\n", "oci://ghcr.io/nvidia/openshell/helm-chart", "oci-chart"),
        ("kubernetes/apps/ai/agents/checks/app/cronjobs.yaml", '                  url = ("https://github.com/NVIDIA/OpenShell/releases/download/v%s/"\n', "github.com/NVIDIA/OpenShell/releases/download/v%s", "file"),
    ],
    "ansible-collections": [
        ("infrastructure/ansible/requirements.yml", "  - name: https://github.com/ansible-collections/community.sops.git\n    type: git\n", "github.com/ansible-collections/community.sops", "git-bundle"),
        ("infrastructure/ansible/requirements.yml", "  - name: git+https://github.com/ansible-collections/ansible.posix.git,1.0.0\n", "github.com/ansible-collections/ansible.posix", "git-bundle"),
    ],
    "windows-files": [
        ("infrastructure/ansible/roles/a/defaults/main.yml", "windows_patch_wsl_url_prefix: 'https://github.com/microsoft/WSL/releases/download/'\n", "github.com/microsoft/WSL/releases/download", "file"),
        ("infrastructure/ansible/roles/a/defaults/main.yml", "  url: https://github.com/google-coral/test_data/raw/release-frogfish/a.tflite\n", "github.com/google-coral/test_data/raw/release-frogfish/a.tflite", "file"),
        ("infrastructure/ansible/roles/a/files/requirements.txt", "tflite-runtime @ https://github.com/google-coral/pycoral/releases/download/v2.0.0/tflite.whl\n", "github.com/google-coral/pycoral/releases/download/v2.0.0/tflite.whl", "file"),
    ],
    "home-assistant-addons": [
        ("kubernetes/apps/a/prepare-config.sh", 'get "https://github.com/NemesisRE/kiosk-mode/releases/download/@{KIOSK_MODE_VERSION}/kiosk-mode.js"\n', "github.com/NemesisRE/kiosk-mode/releases/download/@{KIOSK_MODE_VERSION}/kiosk-mode.js", "file"),
        ("kubernetes/apps/a/prepare-config.sh", 'get "https://github.com/nkcx/ha-pacific-power/archive/refs/tags/@{V}.tar.gz"\n', "github.com/nkcx/ha-pacific-power/archive/refs/tags/@{V}.tar.gz", "file"),
    ],
    "flux-folders": [
        ("kubernetes/apps/monitoring/thanos/app/dashboard/kustomization.yaml", "  - url: https://raw.githubusercontent.com/monitoring-mixins/website/master/assets/thanos/dashboards/rule.json\n", "raw.githubusercontent.com/monitoring-mixins/website/master/assets/thanos/dashboards/rule.json", "file"),
        ("kubernetes/apps/monitoring/pyrra/crds/kustomization.yaml", "  - https://raw.githubusercontent.com/pyrra-dev/pyrra/v0.10.2/a.yaml\n", "raw.githubusercontent.com/pyrra-dev/pyrra/v0.10.2/a.yaml", "file"),
    ],
    "kit-software": [
        ("infrastructure/kit/compose.yaml", "    image: ghcr.io/project-zot/zot-linux-amd64:v2.1.24\n", "ghcr.io/project-zot/zot-linux-amd64", "image"),
        ("infrastructure/kit/compose.yaml", "    image: ghcr.io/charmbracelet/soft-serve:v0.12.4\n", "ghcr.io/charmbracelet/soft-serve", "image"),
    ],
}

# Sources that nobody listed, one or more for each kind of address. Each must fail.
MUST_FAIL = [
    ("kubernetes/flux/meta/helm/a.yaml", "  url: https://new-owner.github.io/charts\n", "new-owner.github.io/charts"),
    ("kubernetes/flux/meta/helm/a.yaml", "---\nkind: HelmRepository\nspec:\n  url: https://charts.example.org/stable/\n", "charts.example.org/stable"),
    ("kubernetes/flux/meta/helm/a.yaml", "  url: oci://ghcr.io/new-owner/charts\n", "oci://ghcr.io/new-owner/charts"),
    ("kubernetes/apps/a/ocirepository.yaml", "  url: oci://ghcr.io/home-operations/charts/new-chart\n", "oci://ghcr.io/home-operations/charts/new-chart"),
    ("kubernetes/flux/meta/git/a.yaml", "  url: https://github.com/new-owner/new-repo\n", "github.com/new-owner/new-repo"),
    ("kubernetes/apps/a/kustomization.yaml", "  - github.com/new-owner/new-repo//deploy?ref=v1\n", "github.com/new-owner/new-repo/deploy"),
    ("kubernetes/apps/a/kustomization.yaml", "  - https://raw.githubusercontent.com/new-owner/new-repo/main/crd.yaml\n", "raw.githubusercontent.com/new-owner/new-repo/main/crd.yaml"),
    ("kubernetes/apps/a/run.sh", "curl -LO https://github.com/new-owner/tool/releases/download/v1/tool # get it\n", "github.com/new-owner/tool/releases/download/v1/tool"),
    ("kubernetes/apps/a/run.sh", "curl -L 'https://github.com/new-owner/tool/blob/main/run.sh?raw=true'\n", "github.com/new-owner/tool/raw/main/run.sh"),
    ("kubernetes/apps/a/run.sh", "curl https://api.github.com/repos/new-owner/tool/tarball/v1\n", "api.github.com/repos/new-owner/tool/tarball/v1"),
    ("kubernetes/apps/a/run.sh", "curl https://codeload.github.com/new-owner/tool/tar.gz/v1\n", "codeload.github.com/new-owner/tool/tar.gz/v1"),
    ("kubernetes/apps/a/run.py", 'url = f"https://github.com/{owner}/{repo}/archive/main.zip"\n', "github.com/{owner}/{repo}/archive/main.zip"),
    ("kubernetes/apps/a/run.py", 'url = "https://github.com/" + name\n', "github.com"),
    ("kubernetes/apps/a/run.py", 'url = f"https://{owner}.github.io/charts"\n', ".github.io/charts"),
    ("infrastructure/ansible/requirements.yml", "  - name: https://github.com/ansible-collections/new.collection.git\n", "github.com/ansible-collections/new.collection"),
    ("infrastructure/terraform/a/.terraform.lock.hcl", 'provider "registry.terraform.io/new-owner/thing" {\n', "registry.terraform.io/new-owner/thing"),
    ("infrastructure/terraform/a/versions.tf", 'terraform {\n  required_providers {\n    thing = { source = "new-owner/thing" }\n  }\n}\n', "registry.terraform.io/new-owner/thing"),
    ("infrastructure/terraform/a/main.tf", 'module "a" {\n  source  = "new-owner/thing/aws//modules/b"\n}\n', "registry.terraform.io/new-owner/thing/aws"),
    ("infrastructure/terraform/a/main.tf", 'module "a" {\n  source = "git::https://github.com/new-owner/module.git?ref=v1"\n}\n', "github.com/new-owner/module"),
    ("Taskfile.yml", "      - brew install new-owner/tap/tool\n", "github.com/new-owner/homebrew-tap"),
    # A module that nobody listed, of an owner that has listed ones.
    ("infrastructure/terraform/modules/aws/identity/kms.tf", 'module "a" {\n  source = "terraform-aws-modules/vpc/aws"\n}\n', "registry.terraform.io/terraform-aws-modules/vpc/aws"),
    # A repository of a listed release is not a release.
    ("kubernetes/apps/a/gitrepository.yaml", "  url: https://github.com/NVIDIA/OpenShell\n", "github.com/NVIDIA/OpenShell"),
    # A new source in a file that has sources without a copy.
    ("infrastructure/terraform/environments/prod/mikrotik/locals.tf", '      "https://raw.githubusercontent.com/new-owner/lists/master/hosts",\n', "raw.githubusercontent.com/new-owner/lists/master/hosts"),
    # not_copied and an exclusion hold only for the files that they name.
    ("kubernetes/apps/a/kustomization.yaml", "  - github.com/fluxcd/flux2/manifests/install?ref=v2\n", "github.com/fluxcd/flux2/manifests/install"),
    ("kubernetes/apps/a/run.sh", "curl -LO https://raw.githubusercontent.com/anudeepND/blacklist/master/adservers.txt\n", "raw.githubusercontent.com/anudeepND/blacklist/master/adservers.txt"),
    ("kubernetes/apps/a/run.sh", "pip install git+https://github.com/grafana/grafana-foundation-sdk@0a1b\n", "github.com/grafana/grafana-foundation-sdk"),
    ("kubernetes/apps/a/gitrepository.yaml", "  url: https://github.com/betterleaks/betterleaks\n", "github.com/betterleaks/betterleaks"),
    ("kubernetes/flux/meta/helm/a.yaml", "  url: https://bjw-s-labs.github.io/helm-charts/other/a.tgz\n", "bjw-s-labs.github.io/helm-charts/other/a.tgz"),
    ("kubernetes/apps/a/gitrepository.yaml", "  url: https://github.com/prometheus-operator/kube-prometheus\n", "github.com/prometheus-operator/kube-prometheus"),
    ("kubernetes/apps/a/gitrepository.yaml", "  url: https://github.com/envoyproxy/gateway\n", "github.com/envoyproxy/gateway"),
    ("kubernetes/apps/a/networkpolicy.yaml", "        - matchName: jrosiene.github.io\n", "jrosiene.github.io"),
]

# The sources that stay without a copy, each in a file that uses it.
NOT_COPIED = {
    "github-cli": (".github/workflows/deploy.yaml", '          curl -fsSL -o gh.tar.gz "https://github.com/cli/cli/releases/download/@{GH_CLI_VERSION}/gh_@{GH_CLI_VERSION#v}_linux_amd64.tar.gz"\n'),
    "flux-install-manifests": ("kubernetes/bootstrap/kustomization.yaml", "  - github.com/fluxcd/flux2/manifests/install?ref=v2.22.2\n"),
    "router-block-lists": ("infrastructure/terraform/environments/prod/mikrotik/locals.tf", '      "https://raw.githubusercontent.com/VeleSila/yhosts/master/hosts",\n'),
    "dashboard-sdk": ("observability/pyproject.toml", '  "sdk @ git+https://github.com/grafana/grafana-foundation-sdk@0a1b#subdirectory=python",\n'),
    "workstation-tools": (".pre-commit-config.yaml", "  - repo: https://github.com/betterleaks/betterleaks\n"),
    "ci-chart": (".github/workflows/observability.yaml", "          curl -fsSL https://bjw-s-labs.github.io/helm-charts/other/app-template-3.7.3.tgz\n"),
    "edge-lab-crds": ("kubernetes/apps/ai/agents/lab/edge-lab/app/crds/build.py", "  git clone --depth 1 --branch v1.10.1 https://github.com/envoyproxy/gateway.git\n"),
    "terrain-check": ("kubernetes/apps/ski-planner/terrain-check/app/scripts/fetch.py", '    address = f"https://codeload.github.com/{repository}/tar.gz/{commit}"\n'),
}


def fix(text: str) -> str:
    return text.replace("@{", "$" + "{")


def scan(path: str, text: str) -> list:
    return sources.scan(path, fix(text), INVENTORY.comment_prefixes(path))


class Find(unittest.TestCase):
    def test_each_class_has_a_case(self):
        self.assertEqual(list(MUST_FIND), [c["id"] for c in INVENTORY.data["classes"]])
        self.assertEqual(len(MUST_FIND), 13)

    def test_each_address_is_found_in_its_class(self):
        for name, cases in MUST_FIND.items():
            for path, text, address, method in cases:
                with self.subTest(name, address=address):
                    self.assertIsNone(INVENTORY.skip(path))
                    found = [f for f in scan(path, text) if f.address == fix(address)]
                    self.assertEqual(len(found), 1, scan(path, text))
                    rule = INVENTORY.rule(found[0])
                    self.assertEqual((rule.kind, rule.id, rule.method), ("class", name, method))

    def test_an_address_that_nobody_listed_fails(self):
        for path, text, address in MUST_FAIL:
            with self.subTest(address, path=path):
                self.assertIsNone(INVENTORY.skip(path))
                unknown = [f.address for f in scan(path, text) if INVENTORY.rule(f) is None]
                self.assertEqual(unknown, [address])

    def test_each_source_without_a_copy_is_found(self):
        self.assertEqual(list(NOT_COPIED), [n["id"] for n in INVENTORY.data["not_copied"]])
        for name, (path, text) in NOT_COPIED.items():
            with self.subTest(name):
                self.assertIsNone(INVENTORY.skip(path))
                rules = [INVENTORY.rule(f) for f in scan(path, text)]
                self.assertEqual([(r.kind, r.id) for r in rules if r], [("not_copied", name)])

    def test_line_number(self):
        found = scan("a.yaml", "a: 1\n\nurl: https://github.com/o/r\n")
        self.assertEqual([(f.line, f.address) for f in found], [(3, "github.com/o/r")])

    def test_other_hosts_are_not_addresses(self):
        for text in ("https://www.github.example.com/a", "https://mygithub.com/a", "https://github.community/a", "ghcr.iot/a", "quay.io/a/b:1"):
            self.assertEqual(scan("a.yaml", f"url: {text}\n"), [], text)


class Exclude(unittest.TestCase):
    def test_a_comment_line_is_excluded_and_the_text_after_a_value_is_not(self):
        self.assertEqual(scan("a/b.yaml", "  # see https://github.com/o/r\n"), [])
        self.assertEqual([f.address for f in scan("a/b.yaml", "x: 1 # see https://github.com/o/r\n")], ["github.com/o/r"])
        self.assertEqual([f.address for f in scan("a/b.json", '"# https://github.com/o/r"\n')], ["github.com/o/r"])

    def test_docs_are_excluded(self):
        self.assertEqual(INVENTORY.skip("docs/operations/ci.md"), "docs")
        self.assertEqual(INVENTORY.skip("kubernetes/apps/a/README.md"), "docs")
        self.assertIsNone(INVENTORY.skip("kubernetes/apps/a/app/helmrelease.yaml"))

    def test_actions_are_excluded_and_downloads_of_a_workflow_are_not(self):
        text = "      - uses: actions/checkout@0a1b # v1\n        run: curl -LO https://github.com/new-owner/tool/releases/download/v1/tool\n"
        found = scan(".github/workflows/a.yaml", text)
        self.assertEqual([f.address for f in found], ["uses:actions/checkout", "github.com/new-owner/tool/releases/download/v1/tool"])
        self.assertEqual(INVENTORY.rule(found[0]).id, "actions")
        self.assertIsNone(INVENTORY.rule(found[1]))


class Rules(unittest.TestCase):
    def errors(self, change) -> str:
        data = copy.deepcopy(INVENTORY.data)
        change(data)
        return "\n".join(sources.Inventory(data).errors)

    def test_the_inventory_is_valid(self):
        self.assertEqual(INVENTORY.errors, [])

    def test_a_wide_pattern_is_refused(self):
        for pattern in ("**", "github.com/**", "github.com/*/*", "github.com/*/*/releases/**", "raw.githubusercontent.com/**", "*.github.io/**", "oci://ghcr.io/**", "ghcr.io/**", "registry.terraform.io/*/*"):
            wide = {"id": "wide", "reason": "x", "addresses": [pattern]}
            with self.subTest(pattern):
                self.assertIn("too wide", self.errors(lambda d, wide=wide: d["exclusions"].append(wide)))
                self.assertIn("too wide", self.errors(lambda d, wide=wide: d["not_copied"].append({**wide, "files": ["a"]})))

    def test_an_entry_needs_its_fields(self):
        self.assertIn("no reason", self.errors(lambda d: d["exclusions"].append({"id": "x", "addresses": ["github.com/o/r"]})))
        self.assertIn("no files", self.errors(lambda d: d["not_copied"].append({"id": "x", "reason": "x", "addresses": ["github.com/o/r"]})))
        self.assertIn("no reason", self.errors(lambda d: d["not_copied"].append({"id": "x", "files": ["a"], "addresses": ["github.com/o/r"]})))
        self.assertIn("gaps is no section", self.errors(lambda d: d.update(gaps=[])))
        self.assertIn("needs files", self.errors(lambda d: d["exclusions"].append({"id": "x", "reason": "x"})))
        self.assertIn("used twice", self.errors(lambda d: d["exclusions"].append({"id": "docs", "reason": "x", "files": ["a"]})))
        self.assertIn("not in methods", self.errors(lambda d: d["classes"][0]["copies"][0].update(method="x")))


class Command(unittest.TestCase):
    def run_in(self, files: dict[str, str]) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text)
            (root / sources.INVENTORY).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / sources.INVENTORY, root / sources.INVENTORY)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            subprocess.run(["git", "-C", tmp, "add", "-A"], check=True)
            return subprocess.run([sys.executable, str(SCRIPT), tmp], check=False, capture_output=True, text=True)

    def test_it_fails_on_a_new_address_and_names_the_line(self):
        run = self.run_in({"kubernetes/a.yaml": "a: 1\nurl: https://github.com/new-owner/new-repo\n"})
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn("::error file=kubernetes/a.yaml,line=2::github.com/new-owner/new-repo is not in", run.stdout)

    def test_it_passes_on_a_listed_address(self):
        run = self.run_in({"kubernetes/a.yaml": "url: oci://ghcr.io/bjw-s/helm\n"})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


class Repository(unittest.TestCase):
    def test_each_address_of_this_repository_is_covered(self):
        covered, unknown = sources.check(ROOT, INVENTORY)
        self.assertEqual([f"{f.path}:{f.line} {f.address}" for f in unknown], [])
        self.assertGreater(len(covered), 0)

    def test_the_ci_domain_has_each_file_that_the_check_reads(self):
        """A path outside the domain would let a pull request skip the check."""
        paths = tomllib.loads((ROOT / ".github/ci/domains.toml").read_text())["domains"]["outside_sources"]["paths"]
        missed = [p for p in sources.tracked(ROOT) if not INVENTORY.skip(p) and p != "LICENSE" and not sources.matches(p, paths)]
        self.assertEqual(missed, [])


if __name__ == "__main__":
    unittest.main()
