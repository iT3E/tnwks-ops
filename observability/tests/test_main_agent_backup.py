"""The daily backup of the main agent was removed with the agent on 2026-12-09
(PR 3023). The labs part of the observability workflow names this file, so
it stays until that list drops it; it holds that no pod of main runs the
agent, its backup or its Control UI.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "kubernetes/apps/ai/agents/main"


def test_no_pod_of_main_runs_the_agent():
    assert not (MAIN / "agent").exists()
    for path in MAIN.rglob("*.yaml"):
        for doc in yaml.safe_load_all(path.read_text()):
            if isinstance(doc, dict) and doc.get("kind") in {
                "Deployment",
                "StatefulSet",
                "CronJob",
            }:
                assert doc["metadata"]["name"] not in {"agent", "ui-proxy"}, path
