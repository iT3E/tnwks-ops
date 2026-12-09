"""The main agent is removed (2026-12-09). Flux applies only the parts of
agents-main that the coordinator of the household uses: the share /vault-main,
its vault server (the target of the route coordinator-vault) and its nightly
backup. Nothing of main runs at site 2."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "kubernetes/apps/ai/agents/main"


def test_flux_applies_only_the_vault_of_main():
    listed = yaml.safe_load((MAIN / "kustomization.yaml").read_text())["resources"]
    assert listed == ["./namespace.yaml", "./backup-mover.yaml", "./vault-share/ks.yaml",
                      "./vault-server/ks.yaml", "./vault-backup/ks.yaml"]


def test_site_2_applies_nothing_of_main():
    text = (ROOT / "kubernetes/clusters/wsl-02/apps/kustomization.yaml").read_text()
    assert "agents/main" not in text
