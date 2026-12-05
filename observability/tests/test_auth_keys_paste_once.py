"""The model key of infra and the household is pasted only when it changed.

In OpenClaw a paste of an API key (models auth paste-api-key) is a new
sign-in even with the same bytes: it gives the auth profile a new
authorization lifetime, and each automation recorded on the old one stops
with "signed in again or replaced" (the dreaming jobs, the heartbeat jobs and
the finance jobs after each pod start, 2026-12-04 and 2026-12-05). So the
auth-keys step keeps the sha256 of the last pasted key in the state and
pastes only when it differs, or when the order step finds no saved profile.
"""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
DEPLOYMENTS = {"infra": ["infra"], "household": ["coordinator", "finance", "health"]}


def auth_keys(domain: str) -> str:
    docs = yaml.safe_load_all((AGENTS / domain / "agent/app/deployment.yaml").read_text())
    (d,) = [d for d in docs if d and d["kind"] == "Deployment"]
    (c,) = [c for c in d["spec"]["template"]["spec"]["initContainers"] if c["name"] == "auth-keys"]
    assert c["command"][:2] == ["sh", "-c"]
    return c["command"][2]


@pytest.mark.parametrize("domain", sorted(DEPLOYMENTS))
def test_the_key_is_pasted_only_when_its_digest_changed(domain):
    script = auth_keys(domain)
    assert 'mark="$OPENCLAW_STATE_DIR/auth-keys"' in script
    assert "umask 077" in script
    assert 'createHash("sha256")' in script
    # The paste sits in the branch of a changed digest, and only there.
    assert script.count("paste-api-key") == 1
    before, after = script.split("paste-api-key")
    branch = before.rsplit("if [", 1)[1]
    assert '2> /dev/null || true)" != "$want" ]; then' in branch
    assert "fi" not in branch.split("then", 1)[1]
    # With no saved profile the next try pastes again, and the digest is
    # kept only after the order step passed.
    assert 'rm -f "$mark/litellm-' in after
    assert after.index("models auth order set") < after.index('"$want" > "$mark/litellm-')
    assert "auth-keys result=done" in script


@pytest.mark.parametrize("domain", sorted(DEPLOYMENTS))
def test_the_marks_are_per_agent(domain):
    script = auth_keys(domain)
    if domain == "infra":
        assert '"$mark/litellm-infra"' in script
    else:
        assert "for id in coordinator finance health; do" in script
        assert '"$mark/litellm-$id"' in script
