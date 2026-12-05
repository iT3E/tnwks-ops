"""The native browser spike left the main agent (docs/apps/browserless.md).

The spike started on main, which runs no pod (replicas 0 since effort 0007),
so it moved to infra (test_infra_native_browser.py). This holds main free of
it: no browser plugin, no Browserless rule in its policies, and Browserless
lets in no pod of main.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "kubernetes/apps/ai/agents/main"
APP = ROOT / "kubernetes/apps/ai/playwright-mcp/app"


def test_main_has_no_browser_plugin():
    c = json.loads((MAIN / "agent/config/openclaw.json").read_text())
    assert "browser" not in c
    assert "browser" not in c["plugins"]["allow"]


def test_main_has_no_browserless_rule():
    for path in ("agent/app/networkpolicy.yaml", "fetch-proxy/app/networkpolicy.yaml", "agent/app/deployment.yaml"):
        text = (MAIN / path).read_text()
        assert "browserless" not in text and "BROWSERLESS" not in text, path


def test_browserless_lets_in_no_pod_of_main():
    assert "agents-main" not in (APP / "browserless-networkpolicy.yaml").read_text()
