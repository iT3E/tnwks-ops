"""The end of the vault servers (effort 0017, WS10; docs/apps/agent-platform.md,
"The vault shares"). Each agent keeps its notes in its workspace, so no trust
domain has a vault server, a route to one or a key for such a route. The files
of the old vaults stay: test_vault_shares.py holds the exports and the claims
of the NFS server, test_infra_vault.py the old vault of infra.
"""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
GATEWAY = ROOT / "kubernetes/apps/ai/mcp-gateway/app"
DOMAINS = ("main", "finance", "infra", "household")
NFS_RULE = ROOT / "kubernetes/apps/storage/nfs-server/admission/nfsvolumes.yaml"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def resources(domain: str) -> list[str]:
    return yaml.safe_load((AGENTS / domain / "kustomization.yaml").read_text())["resources"]


def test_no_trust_domain_has_a_vault_server_and_only_infra_keeps_its_old_vault():
    for domain in DOMAINS:
        listed = [r for r in resources(domain) if "vault" in r]
        kept = ["./vault-share/ks.yaml", "./vault-backup/ks.yaml"] if domain == "infra" else []
        assert listed == kept, domain
        folders = sorted(p.name for p in (AGENTS / domain).iterdir() if p.is_dir() and "vault" in p.name)
        assert folders == sorted(r.split("/")[1] for r in kept), domain


def test_the_gateway_has_no_vault_route_and_no_way_to_a_vault_server():
    config = (GATEWAY / "config/config.yaml").read_text()
    routes = yaml.safe_load(config)["routes"]
    assert routes
    assert not [r["name"] for r in routes if "vault" in r["name"]]
    keys = [k["metadata"] for r in routes for k in r["policies"].get("apiKey", {}).get("keys", [])]
    assert keys
    assert not [k for k in keys if "vault" in k.get("route", "")]
    assert "vault-server" not in config
    assert "vault-server" not in (GATEWAY / "networkpolicy.yaml").read_text()


def test_no_probe_calls_a_vault_route_or_a_vault_server():
    for domain in ("infra", "household"):
        text = (AGENTS / domain / "checks/app/mcp-gateway-probe.yaml").read_text()
        assert "vault" not in text.lower(), domain
    assert "vault" not in (AGENTS / "checks/app/scripts/platform_checks.py").read_text().lower()


def test_no_household_agent_calls_a_vault_server():
    """The switch of effort 0017: the notes are in the workspace of the agent."""
    for name in ("openclaw.json", "openclaw-port.json"):
        text = (AGENTS / "household/agent/config" / name).read_text()
        assert not [s for s in json.loads(text)["mcp"]["servers"].values() if "vault" in s["url"]], name
        assert "_vault" not in text, name
    assert "_vault" not in (AGENTS / "household/agent/config/policy.jsonc").read_text()


def test_no_pod_mounts_an_old_vault():
    """Only the snapshot of infra reads one, and it is no pod in git."""
    found = []
    for path in AGENTS.rglob("*.yaml"):
        if path.name.endswith(".sops.yaml") or "spk13" in path.parts:
            continue
        for d in docs(path):
            if not isinstance(d, dict) or d.get("kind") not in ("Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob"):
                continue
            spec = d["spec"].get("jobTemplate", d)["spec"]["template"]["spec"]
            found += [str(path.relative_to(AGENTS)) for v in spec.get("volumes", [])
                      if v.get("persistentVolumeClaim", {}).get("claimName") in ("vault-ro", "vault-rw")]
    assert found == []


def test_the_volume_rule_lists_the_old_vault_of_infra_only():
    rows = [line.split("'")[1] for line in NFS_RULE.read_text().splitlines()
            if line.strip().startswith("['nfs-vault-")]
    assert sorted(rows) == ["nfs-vault-infra-ro", "nfs-vault-infra-rw"]


def test_no_pod_of_main_leaves_the_dns_of_its_namespace():
    """The label takes a pod out of the DNS of the namespace. The vault server
    was the last pod of main with it."""
    holders = []
    for path in (AGENTS / "main").rglob("*.yaml"):
        if path.name.endswith(".sops.yaml"):
            continue
        for d in docs(path):
            spec = d.get("spec") or {}
            template = spec.get("template") or spec.get("jobTemplate", {}).get("spec", {}).get("template") or {}
            if "agents.home.arpa/dns" in template.get("metadata", {}).get("labels", {}):
                holders.append(str(path.relative_to(AGENTS)))
    assert holders == []
