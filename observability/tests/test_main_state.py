"""The first steps of the cutover of the main agent
(docs/apps/agent-platform-runbook.md, "The cutover of the main agent"):
the state volume, its inbox and its backup policy, in the order of the
runbook, and the same shape as the finance agent.

The inbox is held to the finance agent: the same image, user and node, as
the two agent pods run on one worker. The pod of the main agent and the
later steps are in test_main_agent.py.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/main/agent/app"
REPOSITORY = ROOT / "kubernetes/apps/kopiur-system/agents-main-repository/app/clusterrepository.yaml"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def doc(path: Path) -> dict:
    (only,) = docs(path)
    return only


def listed() -> set[str]:
    resources = yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    return {r.removeprefix("./") for r in resources}


def test_the_inbox_holds_no_secret_and_no_network():
    text = (APP / "state-inbox.yaml").read_text()
    inbox = doc(APP / "state-inbox.yaml")
    assert "secretRef" not in text and "secretKeyRef" not in text
    assert not any("secret" in v for v in inbox["spec"]["template"]["spec"]["volumes"])
    # No policy of the namespace selects this label, so the default deny
    # holds.
    assert inbox["spec"]["template"]["metadata"]["labels"]["app.kubernetes.io/name"] != "agent"
    assert "${" not in text


def test_the_steps_never_meet_in_a_wrong_order():
    now = listed()
    if "state-inbox.yaml" in now:
        assert "pvc.yaml" in now
    if "backup.yaml" in now:
        # Step 2: after the volume, and only to a repository that is in git
        # and grants this namespace.
        assert "pvc.yaml" in now
        assert REPOSITORY.exists()
        allowed = doc(REPOSITORY)["spec"]["allowedNamespaces"]["list"]
        assert "agents-main" in allowed
        # The repository is applied: listed in its directory, and the
        # directory listed for Flux.
        repository_app = yaml.safe_load((REPOSITORY.parent / "kustomization.yaml").read_text())["resources"]
        assert "./clusterrepository.yaml" in repository_app
        apps = yaml.safe_load((ROOT / "kubernetes/clusters/wsl/apps/kustomization.yaml").read_text())["resources"]
        assert "../../../apps/kopiur-system/agents-main-repository/ks.yaml" in apps
