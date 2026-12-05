"""The audit line of the host server of infra goes to Loki and stays there
90 days (docs/apps/host-mcp.md, "The audit log"; owner decision of
2026-12-05, before the write tools go on the route infra-host).

- the container audit of the pod follows the file of the server, reads the
  volume only, runs as the uid of the server, with no token and no key, and
  with the image of the proxy;
- the pod ships its log, but each container other than audit, the step
  files too, is excluded, so only the audit line leaves the node;
- the server redacts with its third layer, --auditEntropyScan;
- the platform agent takes that one stream out of nothing but its own rule
  (the cases are in observability/vector-tests/agent-platform-logs.yaml);
- Loki keeps the stream of the pod 2160h, and each other stream 14 days.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEPLOYMENT = ROOT / "kubernetes/apps/ai/agents/infra/host-mcp/app/deployment.yaml"
VECTOR = ROOT / "kubernetes/apps/monitoring/vector/agent-platform/config/vector.yaml"
VECTOR_TESTS = ROOT / "observability/vector-tests/agent-platform-logs.yaml"
LOKI = ROOT / "kubernetes/apps/monitoring/loki/app/helmrelease.yaml"
FILE = "/audit/ssh-mcp/audit.log"


def template() -> dict:
    (d,) = [d for d in yaml.safe_load_all(DEPLOYMENT.read_text()) if d and d["kind"] == "Deployment"]
    return d["spec"]["template"]


def container(name: str) -> dict:
    (c,) = [c for c in template()["spec"]["containers"] if c["name"] == name]
    return c


def test_the_audit_container_follows_the_file_and_reads_the_volume_only():
    audit = container("audit")
    assert audit["command"] == ["tail", "-n", "+1", "-F", FILE]
    assert audit["image"] == container("proxy")["image"]
    assert audit["volumeMounts"] == [{"name": "audit", "mountPath": "/audit", "readOnly": True}]
    server = container("server")
    assert {"name": "XDG_DATA_HOME", "value": "/audit"} in server["env"]
    assert {"name": "audit", "mountPath": "/audit"} in server["volumeMounts"]
    # The server writes the file with mode 0600 as the uid of the pod.
    assert "runAsUser" not in audit["securityContext"]
    assert template()["spec"]["securityContext"]["runAsUser"] == 65532
    assert audit["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"]}}
    assert "env" not in audit and "envFrom" not in audit
    assert audit["resources"]["limits"]["memory"]


def test_only_the_audit_container_ships():
    meta = template()["metadata"]
    spec = template()["spec"]
    assert meta["labels"]["logs.home.arpa/ship"] == "true"
    excluded = meta["annotations"]["vector.dev/exclude-containers"].split(",")
    names = [c["name"] for c in spec["containers"] + spec.get("initContainers", [])]
    assert sorted(excluded) == sorted(n for n in names if n != "audit")
    assert "audit" in names and "audit" not in excluded


def test_the_server_redacts_by_entropy_too():
    assert "--auditEntropyScan" in container("server")["args"]


def test_the_platform_agent_has_the_one_rule_and_its_tests():
    text = VECTOR.read_text()
    assert ('(string(.kubernetes.pod_namespace) ?? "") == "agents-infra" && '
            '(string(.kubernetes.container_name) ?? "") == "audit" && '
            'starts_with(string(.kubernetes.pod_name) ?? "", "host-mcp-")') in text
    config = yaml.safe_load(text)
    assert config["sinks"]["aggregator"]["inputs"][0] == "allowlist_redact"
    names = [t["name"] for t in yaml.safe_load(VECTOR_TESTS.read_text())["tests"]]
    assert len([n for n in names if n.startswith("host audit:")]) >= 5


def test_loki_keeps_the_stream_90_days_and_the_rest_14():
    (release,) = [d for d in yaml.safe_load_all(LOKI.read_text()) if d]
    limits = release["spec"]["values"]["loki"]["limits_config"]
    assert limits["retention_period"] == "14d"
    assert limits["retention_stream"] == [
        {"selector": '{namespace="agents-infra", app="host-mcp"}', "priority": 1, "period": "2160h"}]
    assert release["spec"]["values"]["loki"]["compactor"]["retention_enabled"] is True
    assert template()["metadata"]["labels"]["app.kubernetes.io/name"] == "host-mcp"
