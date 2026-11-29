"""Check the passive destination and the fields of Wazuh alerts."""
import importlib.util
import json
import re
from ipaddress import ip_address, ip_network
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "kubernetes/apps/security/wazuh-settings/app/scripts"


@pytest.fixture
def monitors(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("test_findings_monitors", SCRIPTS / "monitors.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_an_active_response_channel_stops_reconciliation_before_writes(monitors):
    class Indexer:
        def call(self, method, path):
            assert method == "GET" and "config_type=active_response" in path
            return 200, {"total_hits": 1, "total_hit_relation": "eq"}

    reported = []
    with pytest.raises(monitors.Stop, match="expected zero active response channels"):
        monitors.apply(Indexer(), "fixture", True, print, report_count=reported.append)
    assert reported == [1]


@pytest.mark.parametrize("enabled", [True, False])
def test_settings_wait_for_the_indexer_hook_to_reconcile_the_channel(monitors, enabled):
    class Indexer:
        def __init__(self):
            present = (200, {"config_list": [{"config": monitors.channel()}]})
            absent = (404, {})
            self.responses = iter([absent, present] if enabled else [present, absent])

        def call(self, method, path, ok):
            assert method == "GET" and path.endswith(monitors.CHANNEL_ID)
            assert ok == (200, 404, 503)
            return next(self.responses)

    waits = []
    monitors.wait_for_channel(Indexer(), enabled, 30, waits.append, lambda: 0)
    assert waits == [5]


@pytest.mark.parametrize("level", ["high", "critical"])
def test_monitor_sends_one_static_notification_per_new_rule(monitors, level):
    monitor = monitors.monitor(level, "fixture")
    search = monitor["inputs"][0]["search"]
    assert search["indices"] == ["wazuh-findings-v5-*"]
    assert not search["query"]["_source"]
    action = monitor["triggers"][0]["bucket_level_trigger"]["actions"][0]
    assert action["destination_id"] == monitors.CHANNEL_ID
    assert action["action_execution_policy"]["action_execution_scope"]["per_alert"] == {
        "actionable_alerts": ["NEW"]
    }
    (payload,) = json.loads(action["message_template"]["source"])
    assert set(payload["labels"]) == {"alertname", "cluster", "severity", "rule_agent"}
    # The keys of the new bucket, joined by the alerting plugin: the rule ID, then the
    # agent name (the system), with a comma.
    assert payload["labels"]["rule_agent"] == "{{#ctx.newAlerts}}{{bucket_keys}}{{/ctx.newAlerts}}"
    sources = search["query"]["aggregations"]["rules"]["composite"]["sources"]
    assert [list(source) for source in sources] == [["rule"], ["agent"]]
    assert sources[0]["rule"]["terms"] == {"field": "wazuh.rule.id"}
    assert sources[1]["agent"]["terms"]["script"]["source"] == monitors.AGENT
    assert set(payload["annotations"]) == {"summary", "runbook_url"}
    # The section of the alert in the runbook, as the other security alerts link theirs.
    assert payload["annotations"]["runbook_url"] == (
        "https://github.com/iT3E/tnwks-ops/blob/main/docs/apps/security-platform-runbook.md#wazuhfinding")


@pytest.mark.parametrize("level", ["high", "critical"])
def test_monitor_takes_a_finding_that_the_indexer_writes_up_to_a_day_late(monitors, level):
    """A finding carries the @timestamp of its event, and no time of its own write
    (wazuh-indexer-plugins v5.0.0-rc2, docs/ref/modules/setup/schema.md): each run
    searches the 24 hours before its end, so a finding written after an outage of
    the indexer or a backlog is still in the search of a run."""
    search = monitors.monitor(level, "fixture")["inputs"][0]["search"]["query"]
    (window, severity) = search["query"]["bool"]["filter"]
    assert window == {"range": {"@timestamp": {
        "gte": "{{period_end}}||-24h", "lte": "{{period_end}}", "format": "epoch_millis"}}}
    assert severity == {"term": {"wazuh.rule.level": level}}
    trigger = monitors.monitor(level, "fixture")["triggers"][0]["bucket_level_trigger"]
    assert trigger["condition"]["parent_bucket_path"] == "rules"
    # One alert for each rule and agent while they stay in the window: a NEW alert only.
    assert trigger["actions"][0]["action_execution_policy"]["action_execution_scope"] == {
        "per_alert": {"actionable_alerts": ["NEW"]}}


def test_the_agent_source_names_a_finding_with_no_agent(monitors):
    """A composite source skips a document with no value: the script gives such a
    finding the agent "none", so the monitor still sends it."""
    assert monitors.AGENT == ("doc.containsKey('wazuh.agent.name') && doc['wazuh.agent.name'].size() > 0"
                              " ? doc['wazuh.agent.name'].value : 'none'")


def test_the_role_of_the_monitors_reads_each_field_that_they_search_and_no_other(monitors):
    search = json.dumps(monitors.monitor("high", "fixture")["inputs"][0]["search"])
    used = set(re.findall(r"doc\['([^']+)'\]", search))
    used |= set(re.findall(r'"(@timestamp|wazuh\.[a-z_.]+)"', search))
    roles = json.loads((ROOT / "kubernetes/apps/security/wazuh-settings/app/config/accounts.json").read_text())
    (fls,) = [entry["fls"] for entry in roles["roles"]["tnwks-settings"]["index_permissions"] if "fls" in entry]
    assert used == set(fls) == {"@timestamp", "wazuh.agent.name", "wazuh.rule.id", "wazuh.rule.level"}


def test_the_runbook_link_of_the_monitors_resolves_to_a_heading(monitors):
    """The section that the link names is a heading of the runbook, as GitHub makes
    the anchor: lower case, no punctuation, spaces to dashes."""
    prefix = "https://github.com/iT3E/tnwks-ops/blob/main/"
    assert monitors.RUNBOOK_URL.startswith(prefix)
    path, anchor = monitors.RUNBOOK_URL.removeprefix(prefix).split("#")
    anchors = {re.sub(r"[^a-z0-9 _-]", "", line.lstrip("#").strip().lower()).replace(" ", "-")
               for line in (ROOT / path).read_text().splitlines() if line.startswith("#")}
    assert anchor in anchors


def test_indexer_webhook_exception_is_only_for_its_alertmanager_service():
    wazuh = yaml.safe_load_all((ROOT / "kubernetes/apps/security/wazuh/ks.yaml").read_text())
    server = next(doc for doc in wazuh if doc["metadata"]["name"] == "security-wazuh-server")
    patch = next(p for p in server["spec"]["patches"] if p["target"].get("name") == "wazuh-indexer"
                 and p["target"]["kind"] == "StatefulSet")
    (container,) = yaml.safe_load(patch["patch"])["spec"]["template"]["spec"]["containers"]
    settings = {entry["name"]: entry.get("value") for entry in container["env"]}
    assert settings["opensearch.notifications.core.allowed_config_types"] == "webhook"
    assert settings["plugins.notifications.max_active_responses"] == "0"
    # Each new rule and agent stays its own alert in a run with many: no bound on
    # the actionable alerts of a trigger, so no switch to one action per run.
    assert settings["plugins.alerting.max_actionable_alert_count"] == "-1"
    assert settings["opensearch.notifications.general.filter_by_backend_roles"] == "false"
    denied = [ip_network(cidr.strip()) for cidr in settings[
        "opensearch.notifications.core.http.host_deny_list"].split(",")]
    service = yaml.safe_load((ROOT / "kubernetes/clusters/wsl-02/apps/alertmanager"
                              "/wazuh-webhook-service.yaml").read_text())
    allowed = ip_address(service["spec"]["clusterIP"])
    assert not any(allowed in subnet for subnet in denied)
    four = [subnet for subnet in denied if subnet.version == 4 and subnet.subnet_of(ip_network("10.0.0.0/8"))]
    assert sum(subnet.num_addresses for subnet in four) == ip_network("10.0.0.0/8").num_addresses - 1
    assert all(not first.overlaps(second) for i, first in enumerate(four) for second in four[i + 1:])
