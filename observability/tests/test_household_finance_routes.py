"""The finance routes of the household (effort 0007 in tnwks-coe): since
step 9 of the move of the finance agent into the household (WS7), the
finance entry of the household calls the real routes.

- The key of the finance agent of the household (client household-finance)
  opens the routes finance and finance-vault, and no other route whose
  target is the real finance app or the finance vault server, under any
  client name. Planted breaks add one.
- The finance entry calls fin_firefly and fin_vault, with the tool filters
  of the finance agent of agents-finance, and the values check finds the key
  hash on the route finance-vault. The stub server of the build tests and
  its route went at step 13.
"""

import copy
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "kubernetes/apps/ai/mcp-gateway"
CONFIG = GATEWAY / "app/config/config.yaml"
AGENT = ROOT / "kubernetes/apps/ai/agents/household/agent"
CLIENT = "household-finance"
# The real finance servers: the MCP server of the finance app and the vault
# server of finance (both in agents-finance).
REAL = ("firefly-mcp.agents-finance.", "vault-server.agents-finance.")
# The real routes of the finance agent of the household.
OWN_REAL = {"finance", "finance-vault"}


def gateway() -> dict:
    return yaml.safe_load(CONFIG.read_text())


def route(cfg: dict, name: str) -> dict:
    (r,) = [r for r in cfg["routes"] if r["name"] == name]
    return r


def targets(r: dict) -> list[str]:
    return [t["mcp"]["host"] for b in r["backends"] for t in b["mcp"]["targets"]]


def real_routes_of_the_key(cfg: dict) -> None:
    """The hash of the household finance key (the one that the values check
    of the household pod finds on finance-vault) is on the routes finance
    and finance-vault, under the client household-finance, and named in
    their rules; and on no other route whose target is a real finance
    server, under any client name."""
    (key,) = [k for k in route(cfg, "finance-vault")["policies"]["apiKey"]["keys"]
              if k["metadata"].get("client") == CLIENT]
    for r in cfg["routes"]:
        if not any(host.startswith(f"http://{real}") for host in targets(r) for real in REAL):
            continue
        keys = [k for k in r["policies"]["apiKey"]["keys"] if k["keyHash"] == key["keyHash"]]
        allow = " ".join(x["allow"] for x in r["policies"]["mcpAuthorization"]["rules"])
        if r["name"] in OWN_REAL:
            assert [k["metadata"] for k in keys] == [{"client": CLIENT, "route": r["name"]}], r["name"]
            assert f'apiKey.client == "{CLIENT}"' in allow, r["name"]
        else:
            assert not keys, r["name"]
            assert CLIENT not in [k["metadata"]["client"] for k in r["policies"]["apiKey"]["keys"]], r["name"]
            assert f'"{CLIENT}"' not in allow, r["name"]


def test_the_household_finance_key_opens_the_two_real_finance_routes_only():
    real_routes_of_the_key(gateway())


def _hash_under_another_client(cfg):
    for k in route(cfg, "finance")["policies"]["apiKey"]["keys"]:
        if k["metadata"].get("client") == CLIENT:
            k["metadata"] = {"client": "some-other-name", "route": "finance"}


def _new_route_to_the_app(cfg):
    r = copy.deepcopy(route(cfg, "finance"))
    r["name"] = "another-name"
    cfg["routes"].append(r)


def _client_out_of_the_rule(cfg):
    rule = route(cfg, "finance-vault")["policies"]["mcpAuthorization"]["rules"][0]
    rule["allow"] = rule["allow"].replace(f'apiKey.client == "{CLIENT}" ||', "")


@pytest.mark.parametrize("change", [_hash_under_another_client, _new_route_to_the_app, _client_out_of_the_rule],
                         ids=["the hash under another client", "a new route to the app",
                              "the client out of the rule of the vault"])
def test_a_planted_real_route_fails(change):
    cfg = gateway()
    change(cfg)
    with pytest.raises(AssertionError):
        real_routes_of_the_key(cfg)


def test_the_finance_entry_calls_the_real_routes():
    cfg = json.loads((AGENT / "config/openclaw.json").read_text())
    old = json.loads((AGENT / "../../finance/agent/config/openclaw.json").read_text())
    servers = cfg["mcp"]["servers"]
    base = "http://mcp-gateway.ai.svc.cluster.local:3000"
    assert servers["fin_firefly"]["url"] == f"{base}/finance/mcp"
    assert servers["fin_vault"]["url"] == f"{base}/finance-vault/mcp"
    assert servers["fin_firefly"]["toolFilter"] == old["mcp"]["servers"]["firefly"]["toolFilter"]
    # The filter of the old entry, and the read of an image (read_media_file,
    # 2026-12-06), which the household agents list only.
    vault = servers["fin_vault"]["toolFilter"]["include"]
    assert [t for t in vault if t != "read_media_file"] == old["mcp"]["servers"]["vault"]["toolFilter"]["include"]
    assert "read_media_file" in vault
    for name in ("fin_firefly", "fin_vault"):
        assert servers[name]["headers"] == {"Authorization": "Bearer ${MCP_KEY_FINANCE}"}, name
    for name, server in servers.items():
        assert "/household-finance-stub/" not in server["url"], name
    deployment = (AGENT / "app/deployment.yaml").read_text()
    assert f"check_hash MCP_KEY_FINANCE 'metadata: {{client: {CLIENT}, route: finance-vault}}'" in deployment


def test_no_route_and_no_pod_of_the_stub_is_left():
    assert "household-finance-stub" not in [r["name"] for r in gateway()["routes"]]
    assert not (ROOT / "kubernetes/apps/ai/agents/household/finance-stub").exists()
