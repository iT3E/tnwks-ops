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


def test_after_the_seed_the_coordinator_calls_the_ten_tools_of_the_vault():
    """Step 3 of the seed: the three write tools join the six read tools in
    the filter of coord_vault, with read_media_file (2026-12-06), the read of
    an image such as a screenshot: the ten of the route coordinator-vault."""
    import json
    config = json.loads((AGENTS / "household/agent/config/openclaw.json").read_text())
    tools = config["mcp"]["servers"]["coord_vault"]["toolFilter"]["include"]
    gateway = yaml.safe_load((ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml").read_text())
    (route,) = [r for r in gateway["routes"] if r["name"] == "coordinator-vault"]
    rule = route["policies"]["mcpAuthorization"]["rules"][0]["allow"]
    assert len(tools) == 10 == len(set(tools))
    assert all(f'"{t}"' in rule for t in tools)


def test_each_household_vault_server_lists_the_read_of_an_image():
    """A screenshot in a vault is an image: read_text_file gives no image,
    read_media_file gives it as an MCP image block, which OpenClaw passes to
    the model (the household models take image input)."""
    import json
    config = json.loads((AGENTS / "household/agent/config/openclaw.json").read_text())
    gateway = yaml.safe_load((ROOT / "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml").read_text())
    for server, name in (("coord_vault", "coordinator-vault"), ("fin_vault", "finance-vault")):
        entry = config["mcp"]["servers"][server]
        assert entry["url"].endswith(f"/{name}/mcp")
        assert "read_media_file" in entry["toolFilter"]["include"]
        (route,) = [r for r in gateway["routes"] if r["name"] == name]
        assert '"read_media_file"' in route["policies"]["mcpAuthorization"]["rules"][0]["allow"]
