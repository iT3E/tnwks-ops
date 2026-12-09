"""The main agent was removed on 2026-12-09 (PR 3023).

Of kubernetes/apps/ai/agents/main only the parts that serve the household
stay: the share /vault-main of the coordinator with its vault server (the
target of the route coordinator-vault) and its nightly backup, and the
fetch proxy of the shared browser (playwright-mcp). This file holds that
no other part of main comes back, and that no file of the cluster or of
bin/ loads a removed part.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "kubernetes/apps/ai/agents/main"
KEPT = {
    "namespace.yaml",
    "backup-mover.yaml",
    "kustomization.yaml",
    "fetch-proxy",
    "vault-share",
    "vault-server",
    "vault-backup",
}
RESOURCES = [
    "./namespace.yaml",
    "./backup-mover.yaml",
    "./fetch-proxy/ks.yaml",
    "./vault-share/ks.yaml",
    "./vault-server/ks.yaml",
    "./vault-backup/ks.yaml",
]
REMOVED = re.compile(
    r"agents/main/(agent|checks|cluster-mcp|flux-mcp|github-mcp|github-token|host-mcp|read-access|sandbox-gateway"
    r"|site2|terraform-mcp)\b|bin/main-(app|mcp)-key"
)


def test_only_the_parts_of_the_household_stay():
    assert {p.name for p in MAIN.iterdir()} == KEPT
    assert yaml.safe_load((MAIN / "kustomization.yaml").read_text())["resources"] == RESOURCES


def test_no_file_of_the_cluster_or_of_bin_loads_a_removed_part():
    found = []
    for base in ("kubernetes", "bin"):
        for path in sorted((ROOT / base).rglob("*")):
            if not path.is_file() or path.suffix not in {
                ".yaml",
                ".yml",
                ".json",
                ".sh",
                ".py",
                "",
            }:
                continue
            try:
                text = path.read_text()
            except UnicodeDecodeError:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if REMOVED.search(line) and not line.lstrip().startswith(("#", "//")):
                    found.append(f"{path.relative_to(ROOT)}:{number}")
    assert found == []
