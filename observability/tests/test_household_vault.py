"""The seed of the share of the coordinator (docs/apps/agent-platform.md,
"The seed of the share of the coordinator"): the seed Job of finance in the
household trust domain, from the copy of the vault on the state volume of
the household agent to its claim vault-rw on the export /vault-main, the
share that the route coordinator-vault serves.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def as_household(node):
    return yaml.safe_load(yaml.safe_dump(node).replace("agents-finance", "agents-household")
                          .replace("agents/finance/", "agents/household/"))


def without_decisions(node):
    for d in node:
        if d["kind"] != "Job":
            continue
        spec = d["spec"]["template"]["spec"]
        for c in spec.get("initContainers", []) + spec["containers"]:
            for e in c.get("env", []):
                if e["name"] in ("SKIP", "TAKE"):
                    e["value"] = ""
    return node


def test_the_seed_of_the_coordinator_is_the_seed_of_finance_in_the_household():
    """The seed Job of finance (test_vault_seed.py) with the names of the
    household, and the decisions of the owner on its findings (SKIP, TAKE)."""
    for name in ("ks.yaml", "app/kustomization.yaml", "app/job.yaml"):
        finance = docs(AGENTS / "finance/vault-seed" / name)
        household = docs(AGENTS / "household/vault-seed" / name)
        assert [as_household(d) for d in finance] == without_decisions(household), name
    assert (AGENTS / "household/vault-seed/app/seed.mjs").read_bytes() == \
        (AGENTS / "finance/vault-seed/app/seed.mjs").read_bytes()


def test_the_seed_runs_on_the_node_of_the_household_agent():
    (job,) = docs(AGENTS / "household/vault-seed/app/job.yaml")
    (agent,) = [d for d in docs(AGENTS / "household/agent/app/deployment.yaml") if d["kind"] == "Deployment"]
    assert job["spec"]["template"]["spec"]["nodeSelector"] == agent["spec"]["template"]["spec"]["nodeSelector"]


def test_the_seed_writes_the_share_of_the_coordinator_on_the_export_of_main():
    volumes = {d["metadata"]["name"]: d for d in docs(AGENTS / "household/vault-share/app/volumes.yaml")}
    rw = volumes["nfs-vault-household-rw"]
    assert rw["spec"]["claimRef"] == {"namespace": "agents-household", "name": "vault-rw"}
    assert rw["spec"]["nfs"]["path"] == "/vault-main"
    assert rw["spec"]["nfs"]["readOnly"] is False


def test_the_seed_ran_once_and_is_not_listed_and_main_has_none():
    resources = yaml.safe_load((AGENTS / "household/kustomization.yaml").read_text())["resources"]
    assert not [r for r in resources if "seed" in r]
    assert not (AGENTS / "main/vault-seed").exists()


def test_no_household_agent_calls_a_vault_server_and_the_routes_stay():
    """The switch of effort 0017: the notes are in the workspace of the agent.
    The two routes and the keys of the household on them stay for a way back,
    until the vault servers are retired (WS10)."""
    import json
    for name in ("openclaw.json", "openclaw-port.json"):
        text = (AGENTS / "household/agent/config" / name).read_text()
        assert not [s for s in json.loads(text)["mcp"]["servers"].values() if "vault" in s["url"]], name
        assert "_vault" not in text, name
    assert "_vault" not in (AGENTS / "household/agent/config/policy.jsonc").read_text()
    gateway = yaml.safe_load((ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml").read_text())
    for name, client in (("coordinator-vault", "coordinator"), ("finance-vault", "household-finance")):
        (route,) = [r for r in gateway["routes"] if r["name"] == name]
        assert client in [k["metadata"]["client"] for k in route["policies"]["apiKey"]["keys"]], name
