"""The ask list of the write guard (Design Doc of effort 0007, section
4.2.8): each write of infra in a repository whose image or action tnwks-ops
takes by automerge asks the owner, and each write in app-repo-template too.

The list in git (kubernetes/apps/ai/agents/infra/write-guard/app/
ask-repositories.txt) must be the list that this test derives from the
source of tnwks-ops:

- the images ghcr.io/it3e/<name> that the manifests and the JSON configs
  under kubernetes/ pin (the OpenShell sandbox image of infra is in its
  openclaw.json),
  whose last Renovate rule of .github/renovate/autoMerge.json5 that holds
  for every update automerges them, each to its source repository by
  IMAGE_REPOSITORIES below;
- the iT3E actions and reusable workflows that the workflows pin, each to
  its repository, when a rule automerges them;
- app-repo-template, by the design.

The test fails when an automerged image has no entry in
IMAGE_REPOSITORIES, and when the list in git differs from the derived one.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASK = ROOT / "kubernetes/apps/ai/agents/infra/write-guard/app/ask-repositories.txt"
AUTOMERGE = ROOT / ".github/renovate/autoMerge.json5"
GITHUB_ROOT = ROOT / "infrastructure/terraform/environments/prod/github/main.tf"
OWNER = "iT3E"

# The source repository of each image of ours, by the name that tnwks-ops
# knows: the label org.opencontainers.image.source of the image, or the
# comment at its pin. A repository that was renamed keeps its old name
# here; the write guard matches each entry by its ID.
IMAGE_REPOSITORIES = {
    "tnwks-agent-image": "tnwks-agent-image",
    "tnwks-diagram-mcp": "tnwks-diagram-mcp",
    "tnwks-finance-sync": "tnwks-finance-sync",
    "tnwks-git-gate": "tnwks-git-gate",
    "tnwks-host-mcp": "tnwks-host-mcp",
    "tnwks-mealie-mcp": "tnwks-mealie-mcp",
    "tnwks-model-bridge": "tnwks-model-bridge",
    "tnwks-packing-api": "tnwks-packing-api",
    "tnwks-sandbox-image": "tnwks-sandbox-image",
    "tnwks-ski-planner": "tnwks-ski-planner",
    "tnwks-things-api": "tnwks-things-api",
    "tnwks-transcriber": "tnwks-transcriber",
    "tnwks-transcriber-web": "tnwks-transcriber-web",
    "tnwks-vault-mcp": "tnwks-vault-mcp",
    "tnwks-workflow-agents": "tnwks-workflow-agents",
}
# The design names it: each write in the template of the app repositories
# asks.
# tnwks-agent-image is the image infra itself runs. Since 2026-12-17
# Renovate opens its updates and never merges them (autoMerge.json5), so
# the derivation drops it. Since 2026-12-20 it is not asked (design 0011
# v1.3): the review ruleset of its main asks for the approval of the
# reviewer App, CODEOWNERS sends its owner-only paths to the owner, and its
# image reaches infra only through a pin that the owner merges.
BY_THE_DESIGN = {"app-repo-template"}
# Design 0011 v1.3 of tnwks-coe: a public repository with the review ruleset
# (root prod/github) leaves the list. GitHub then asks for one approval on
# the last push, the approval of the reviewer App on a model yes, and the
# code owner review of the owner on each owner-only path of its CODEOWNERS.
# In github-workflows the actions, the reusable workflows and the Renovate
# presets that tnwks-ops takes by automerge are all owner-only paths. The
# seven other public repositories followed on 2026-12-21: outside their
# owner-only paths the approval of the reviewer App is the control.
# tnwks-mealie-mcp (effort 0021) is public with the same ruleset and a
# CODEOWNERS file since its first release.
REVIEWED = {"github-workflows", "tnwks-agent-image", "app-repo-template", "tnwks-diagram-mcp", "tnwks-git-gate", "tnwks-mealie-mcp", "tnwks-model-bridge", "tnwks-sandbox-image", "tnwks-vault-mcp", "tnwks-workflow-agents"}
# A public repository with no review ruleset yet: the gate list of the write
# guard asks for a green Merge gate on each merge of infra there.
GATED = {"tnwks-ski-planner"}
# The conditions of a Renovate rule other than the package and the
# datasource: a rule with one of them holds for some updates only.
CONDITIONS = ("matchUpdateTypes", "matchFileNames", "matchCurrentVersion", "matchManagers", "matchDepTypes",
              "matchCurrentValue", "matchNewValue")


def json5(text: str) -> dict:
    """The JSON5 of the Renovate config: comment lines, bare keys and
    trailing commas (the forms that file keeps)."""
    lines = [x for x in text.splitlines() if not x.strip().startswith("//")]
    text = re.sub(r'(?m)^(\s*)(\$?[A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', "\n".join(lines))
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def matches(pattern: str, name: str) -> bool:
    if pattern.startswith("/") and pattern.endswith("/") and len(pattern) > 1:
        return re.search(pattern[1:-1], name) is not None
    if pattern.startswith("/") and pattern.endswith("/i"):
        return re.search(pattern[1:-2], name, re.IGNORECASE) is not None
    return pattern == name


def applies(rule: dict, name: str, datasource: str) -> bool:
    """Renovate's rule for matchPackageNames: one positive pattern holds
    (or there is none), and no negated one does."""
    if "matchDatasources" in rule and datasource not in rule["matchDatasources"]:
        return False
    patterns = rule.get("matchPackageNames")
    if patterns is None:
        return True
    positive = [p for p in patterns if not p.startswith("!")]
    negative = [p[1:] for p in patterns if p.startswith("!")]
    if positive and not any(matches(p, name) for p in positive):
        return False
    return not any(matches(p, name) for p in negative)


def automerged(rules: list[dict], name: str, datasource: str) -> bool:
    """True when some update of the package merges with no human: the last
    rule that holds for each update decides, and a later rule that holds
    for some updates only and automerges adds to it."""
    decision = False
    for rule in rules:
        if "automerge" not in rule or not applies(rule, name, datasource):
            continue
        if not any(c in rule for c in CONDITIONS):
            decision = rule["automerge"]
        elif rule["automerge"]:
            decision = True
    return decision


def tracked(*pathspecs: str) -> list[Path]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--", *pathspecs], capture_output=True, text=True,
                         check=True).stdout
    return [ROOT / x for x in out.splitlines() if x]


def our_images() -> set[str]:
    names = set()
    for path in tracked("kubernetes/**.yaml", "kubernetes/**.yml", "kubernetes/**.json"):
        names |= {m.lower() for m in re.findall(r"(?i)\bghcr\.io/it3e/([a-z0-9._-]+)", path.read_text())}
    return names


def our_actions() -> set[str]:
    names = set()
    for path in tracked(".github/workflows/*.yaml", ".github/workflows/*.yml", ".github/actions/**"):
        names |= set(re.findall(r"uses:\s*iT3E/([A-Za-z0-9._-]+)", path.read_text()))
    return names


def derived() -> set[str]:
    rules = json5(AUTOMERGE.read_text())["packageRules"]
    images = {i for i in our_images() if automerged(rules, f"ghcr.io/it3e/{i}", "docker")}
    missing = images - set(IMAGE_REPOSITORIES)
    assert not missing, f"an automerged image with no source repository in IMAGE_REPOSITORIES: {sorted(missing)}"
    actions = {a for a in our_actions() if automerged(rules, f"{OWNER}/{a}", "github-tags")}
    asked = {IMAGE_REPOSITORIES[i] for i in images} | actions | BY_THE_DESIGN
    return {f"{OWNER}/{r}" for r in asked - REVIEWED - GATED}


def repository_blocks() -> dict[str, str]:
    """The block of each repository in the root prod/github, by its name."""
    blocks, name = {}, None
    for line in GITHUB_ROOT.read_text().splitlines():
        m = re.fullmatch(r"    ([A-Za-z0-9._-]+) = \{", line)
        if m:
            name = m.group(1)
            blocks[name] = ""
        elif name:
            blocks[name] += line + "\n"
    return blocks


def in_git() -> list[str]:
    return [x.strip() for x in ASK.read_text().splitlines() if x.strip() and not x.lstrip().startswith("#")]


def test_the_ask_list_is_the_derived_list():
    assert sorted(in_git()) == sorted(derived())


def test_a_gated_repository_is_on_the_gate_list():
    gate = ASK.with_name("gate-repositories.txt").read_text().splitlines()
    assert {f"{OWNER}/{r}" for r in GATED} <= set(gate)


def test_the_ask_list_is_sorted_with_one_entry_a_line():
    entries = in_git()
    assert entries == sorted(set(entries), key=str.lower)
    for e in entries:
        assert re.fullmatch(rf"{OWNER}/[A-Za-z0-9._-]+", e), e


def test_the_derived_list_today():
    """The 11 repositories of the design on 2026-12-01, the diagram server
    of infra since 2026-12-05, and the OpenShell sandbox image of infra
    (openclaw.json) and the git gate of infra since 2026-12-07: the host
    server of the main agent is reviewed, so not asked. The ski planner
    was on it from 2026-12-30 to 2026-12-31 (GATED)."""
    names = {e.split("/")[1] for e in derived()}
    assert len(names) == 5
    assert {"tnwks-finance-sync", "tnwks-packing-api", "tnwks-things-api", "tnwks-transcriber",
            "tnwks-transcriber-web"} <= names
    assert not names & (REVIEWED | GATED)
    assert "tnwks-agent-image" not in names
    assert "github-workflows" not in names
    assert "tnwks-host-mcp" not in names
    assert "tnwks-ops" not in names


@pytest.mark.parametrize("rule,name,want", [
    # Our own images automerge, and a later reviewed rule for one of them wins.
    ([{"matchDatasources": ["docker"], "matchPackageNames": ["/^ghcr\\.io\\/it3e\\//"], "automerge": True},
      {"matchDatasources": ["docker"], "matchPackageNames": ["ghcr.io/it3e/x"], "automerge": False}],
     "ghcr.io/it3e/x", False),
    ([{"matchDatasources": ["docker"], "matchPackageNames": ["/^ghcr\\.io\\/it3e\\//"], "automerge": True},
      {"matchDatasources": ["docker"], "matchPackageNames": ["ghcr.io/it3e/x"], "automerge": False}],
     "ghcr.io/it3e/y", True),
    # A review rule that negates our images does not hold for them.
    ([{"matchPackageNames": ["/^ghcr\\.io\\/it3e\\//"], "automerge": True},
      {"matchPackageNames": ["!/^ghcr\\.io\\/it3e\\//"], "automerge": False}], "ghcr.io/it3e/y", True),
    # A later rule that automerges some updates (patches) asks too.
    ([{"matchPackageNames": ["ghcr.io/it3e/z"], "automerge": False},
      {"matchUpdateTypes": ["patch"], "automerge": True}], "ghcr.io/it3e/z", True),
    # A rule that reviews some updates only does not take the automerge back.
    ([{"matchPackageNames": ["ghcr.io/it3e/z"], "automerge": True},
      {"matchUpdateTypes": ["major"], "automerge": False}], "ghcr.io/it3e/z", True),
    ([{"matchPackageNames": ["iT3E/github-workflows"], "automerge": True}], "iT3E/github-workflows", True),
    ([], "ghcr.io/it3e/z", False),
])
def test_the_rule_reading_holds_for_planted_rules(rule, name, want):
    assert automerged(rule, name, "docker") is want


def test_a_new_automerged_image_with_no_entry_fails(monkeypatch):
    images = our_images()
    monkeypatch.setattr(sys.modules[__name__], "our_images", lambda: images | {"tnwks-new-thing"})
    with pytest.raises(AssertionError, match="tnwks-new-thing"):
        derived()


def test_a_list_that_misses_a_repository_fails(monkeypatch):
    entries = in_git()
    monkeypatch.setattr(sys.modules[__name__], "in_git", lambda: entries[1:])
    with pytest.raises(AssertionError):
        test_the_ask_list_is_the_derived_list()


def test_each_reviewed_repository_has_the_review_ruleset():
    blocks = repository_blocks()
    for name in REVIEWED:
        assert "review = local.review_ruleset" in blocks.get(name, ""), name


def test_a_reviewed_repository_with_no_review_ruleset_fails(monkeypatch):
    blocks = repository_blocks()
    blocks["github-workflows"] = blocks["github-workflows"].replace("review = local.review_ruleset", "")
    monkeypatch.setattr(sys.modules[__name__], "repository_blocks", lambda: blocks)
    with pytest.raises(AssertionError):
        test_each_reviewed_repository_has_the_review_ruleset()
