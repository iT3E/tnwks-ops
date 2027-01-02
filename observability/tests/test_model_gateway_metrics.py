"""The metrics of the model gateway (kubernetes/apps/ai/litellm, docs/apps/litellm.md, "Metrics").

The gateway makes its series from a keep list (configmap.yaml): each metric
that the list names, with the labels that it names and no other. These tests
read the files:

- the keep list names only the kept labels, never a label of a person, a
  device or a key, and no setting adds a label;
- the cap of the series of each metric keeps the worst case under the gate of
  the design (5,000 series);
- the scrape (helmrelease.yaml, serviceMonitor) sends the key of the scrape,
  keeps only the series of the keep list, and writes `undeclared` for each
  key name that is not in its declared list, which these tests name;
- the key of the scrape is pinned in plain text (scripts/ensure_keys.py): its
  model list is a name that is no model and its only route is /metrics, and
  an entry with other values is refused before any call; an agent entry
  with no model list takes the models of PINNED, and one that lists other
  models is refused;
- the daily check (scripts/key_check.py, key-check.yaml) calls each model
  name of the config with that key, passes only when each call is refused,
  and never prints the key; it takes the names of each agent key from
  PINNED, so an agent entry with no model list passes and one that lists
  other models fails before any call.

At the pinned release (v1.109.1) the facts below are in the source:
`prometheus_metrics_config` and `prometheus_metrics_max_series_per_metric`
(litellm/__init__.py), the labels of each metric
(litellm/types/integrations/prometheus.py, PrometheusMetricLabels), and
/metrics asks for a key by default (require_auth_for_metrics_endpoint). A key
that is not an admin key reads /metrics only when its allowed_routes name it
(litellm/proxy/auth/route_checks.py).
"""

import http.server
import importlib.util
import json
import re
import threading
from pathlib import Path
from typing import ClassVar

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/litellm/app"
CONFIGMAP = APP / "configmap.yaml"
HELMRELEASE = APP / "helmrelease.yaml"
KUSTOMIZATION = APP / "kustomization.yaml"
KEY_CHECK = APP / "key-check.yaml"
ENSURE_KEYS = APP / "scripts/ensure_keys.py"
KEY_CHECK_SCRIPT = APP / "scripts/key_check.py"
SCRAPE_SECRET = "secret-metrics-scrape.sops.yaml"

# The metrics of the keep list and their kind at the pinned release.
KEPT = {"litellm_proxy_total_requests_metric": "counter", "litellm_proxy_failed_requests_metric": "counter",
        "litellm_request_total_latency_metric": "histogram", "litellm_input_tokens_metric": "counter",
        "litellm_output_tokens_metric": "counter"}
# The labels that a series may keep: the name of the key, the name asked for,
# the provider and the status (design section 4.2.8, step 2).
ALLOWED = {"api_key_alias", "requested_model", "api_provider", "status_code", "exception_status"}
# Never: a person, a device, a session, or the hash of a key.
FORBIDDEN = {"end_user", "user", "user_email", "user_alias", "client_ip", "user_agent", "hashed_api_key",
             "team", "team_alias", "org_id", "org_alias", "project_id", "project_alias", "tag"}
# The histogram of the pinned release: 17 bounds, +Inf, _sum and _count.
HISTOGRAM_SERIES = 20
# The gate of the design: the new metric names of a step stay under it.
GATE = 5000
# The key names that the scrape keeps as they are. The key of each trust
# domain, the keys of the ski planner and the transcriber, the key of the scrape, "None" (a call with no
# valid key) and "other" (the cap). Each other name reads `undeclared`.
DECLARED = {"agents-main", "agents-finance", "agents-workflows", "agents-coordinator",
            "agents-household-finance", "agents-health", "agents-infra", "agents-lab", "ski-planner", "transcriber",
            "metrics-scrape", "None", "other"}
# The keys of the agents of the household and infra trust domains (effort
# 0007), each with its own names. The finance agent of the household calls the
# names of finance with a key of its own. The infra key also lists
# agents-infra-bedrock, its second model (Claude Opus on Bedrock), and the
# recall models of its active memory: Haiku and Sonnet on the model bridge (in
# use) and on Bedrock (the backup). The two household keys list the recall
# models of the household: the bridge of the coordinator (main) and
# agents-household-*-bedrock.
AGENT_KEYS = {
    "agents-coordinator": [
        "agents-coordinator", "agents-coordinator-embeddings",
        "claude-haiku-bridge-main", "claude-sonnet-bridge-main",
        "agents-household-haiku-bedrock", "agents-household-sonnet-bedrock",
        # Realtime Talk of the household Gateway (effort 0019).
        "gpt-realtime-2.1",
    ],
    "agents-household-finance": [
        "agents-finance", "agents-finance-embeddings",
        "claude-haiku-bridge-main", "claude-sonnet-bridge-main",
        "agents-household-haiku-bedrock", "agents-household-sonnet-bedrock",
    ],
    "agents-health": ["agents-health", "agents-health-embeddings"],
    "agents-infra": [
        "agents-infra", "agents-infra-embeddings", "agents-infra-bedrock",
        "claude-haiku-bridge-infra", "claude-sonnet-bridge-infra",
        "agents-infra-haiku-bedrock", "agents-infra-sonnet-bedrock",
        # Speech of split-mode Talk, the voice spike of effort 0019.
        "voice-stt", "voice-tts", "voice-tts-elevenlabs", "gpt-realtime-2.1",
    ],
}
INFRA_AGENT = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/openclaw.json"


def config():
    return yaml.safe_load(yaml.safe_load(CONFIGMAP.read_text())["data"]["config.yaml"])


def endpoint():
    values = yaml.safe_load(HELMRELEASE.read_text())["spec"]["values"]
    monitors = values["serviceMonitor"]
    assert list(monitors) == ["app"]
    assert monitors["app"]["serviceName"] == "litellm-app"
    [only] = monitors["app"]["endpoints"]
    return only


def relabel(labels, rules):
    """Prometheus metric relabeling: keep, replace (the default), labeldrop.
    Each regex is anchored. Returns None for a dropped series."""
    labels = dict(labels)
    for rule in rules:
        action = rule.get("action", "replace")
        regex = re.compile(f"^(?:{rule.get('regex', '(.*)')})$")
        if action == "labeldrop":
            labels = {name: value for name, value in labels.items() if not regex.match(name)}
            continue
        value = rule.get("separator", ";").join(labels.get(name, "") for name in rule["sourceLabels"])
        match = regex.match(value)
        if action == "keep":
            if not match:
                return None
        elif action == "replace":
            if match:
                result = match.expand(rule.get("replacement", "$1").replace("$", "\\"))
                if result:
                    labels[rule["targetLabel"]] = result
                else:
                    labels.pop(rule["targetLabel"], None)
        else:
            raise AssertionError(f"action {action} is not in this model")
    return labels


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_keep_list_names_only_the_kept_labels():
    settings = config()["litellm_settings"]
    assert settings["callbacks"] == ["prometheus"]
    groups = settings["prometheus_metrics_config"]
    named = [metric for group in groups for metric in group["metrics"]]
    assert sorted(named) == sorted(KEPT), "each kept metric once, and no other"
    for group in groups:
        # A group with no label list keeps each label of its metrics.
        labels = set(group["include_labels"])
        assert labels, group["group"]
        assert labels <= ALLOWED, (group["group"], sorted(labels - ALLOWED))
        assert not labels & FORBIDDEN
        assert {"api_key_alias", "requested_model", "api_provider"} <= labels, group["group"]
    # No setting that adds a label to each metric, and /metrics keeps its key.
    for name in settings:
        assert not name.startswith(("custom_prometheus", "prometheus_emit", "prometheus_exclude")), name
        assert name not in ("prometheus_deployment_and_latency_caller_identity",
                            "prometheus_user_budget_label_include_email_alias"), name
    assert settings.get("require_auth_for_metrics_endpoint", True) is True
    assert "prometheus" not in json.dumps(config()["general_settings"]).lower()


def test_the_cap_keeps_the_worst_case_under_the_gate():
    cap = config()["litellm_settings"]["prometheus_metrics_max_series_per_metric"]
    assert isinstance(cap, int) and cap > 0
    # Each metric has `cap` label sets and one overflow set ("other").
    worst = sum((cap + 1) * (HISTOGRAM_SERIES if kind == "histogram" else 1) for kind in KEPT.values())
    assert worst < GATE, worst


def test_the_scrape_sends_the_key_of_the_scrape():
    point = endpoint()
    assert point["path"] == "/metrics" and point["port"] == "http"
    assert point["authorization"] == {"type": "Bearer",
                                      "credentials": {"name": "litellm-metrics-scrape", "key": "token"}}
    resources = yaml.safe_load(KUSTOMIZATION.read_text())["resources"]
    assert f"./{SCRAPE_SECRET}" in resources


def test_the_secret_of_the_scrape_key_is_in_git():
    """Fails until the lead adds the encrypted file (the two editor scripts of
    the report of step 2). Its name and key only: no value is read."""
    text = (APP / SCRAPE_SECRET).read_text()
    assert re.search(r"(?m)^\s+name: litellm-metrics-scrape$", text)
    assert re.search(r"(?m)^\s+token: ENC\[", text), "the value is encrypted"


def test_the_scrape_keeps_only_the_series_of_the_keep_list():
    rules = endpoint()["metricRelabelings"]
    kept = set()
    for metric, kind in KEPT.items():
        kept |= {f"{metric}_{end}" for end in (("bucket", "sum", "count") if kind == "histogram" else ("total",))}
    others = {f"{metric}_created" for metric in KEPT} | {
        "litellm_in_flight_requests", "litellm_spend_metric_total", "litellm_deployment_state",
        "litellm_llm_api_latency_metric_bucket", "process_resident_memory_bytes", "python_gc_objects_collected_total"}
    for name in kept:
        assert relabel({"__name__": name, "api_key_alias": "agents-main"}, rules) is not None, name
    for name in others:
        assert relabel({"__name__": name, "api_key_alias": "agents-main"}, rules) is None, name


def test_the_scrape_names_the_declared_key_names():
    rules = endpoint()["metricRelabelings"]
    [declared] = [rule for rule in rules if rule.get("targetLabel") == "__tmp_declared"]
    assert set(declared["regex"].split("|")) == DECLARED
    # Each trust domain of the gateway config has its key name in the list,
    # and so does the second key of the name agents-finance.
    domains = set(config()["router_settings"]["model_group_alias"])
    assert domains | {"agents-household-finance"} == {name for name in DECLARED if name.startswith("agents-")}


@pytest.mark.parametrize("alias, shown", [
    ("agents-main", "agents-main"), ("transcriber", "transcriber"), ("metrics-scrape", "metrics-scrape"),
    ("None", "None"), ("other", "other"), ("made-by-hand", "undeclared"), ("agents-main-old", "undeclared"),
    ("Agents-Main", "undeclared"), ("", None)])
def test_a_key_name_outside_the_list_reads_undeclared(alias, shown):
    rules = endpoint()["metricRelabelings"]
    labels = {"__name__": "litellm_proxy_total_requests_metric_total", "requested_model": "agents-main",
              "status_code": "200"}
    if alias:
        labels["api_key_alias"] = alias
    out = relabel(labels, rules)
    assert out.get("api_key_alias") == shown
    assert "__tmp_declared" not in out
    assert {name: value for name, value in out.items() if name != "api_key_alias"} == {
        name: value for name, value in labels.items() if name != "api_key_alias"}


@pytest.fixture
def ensure_keys(monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    module = load(ENSURE_KEYS, "ensure_keys_under_test")
    calls = []

    def fake(method, path, body=None):
        calls.append((method, path, body))
        return (404, {}) if method == "GET" else (200, {})

    monkeypatch.setattr(module, "call", fake)
    return module, calls


def test_the_scrape_key_is_pinned_in_plain_text(ensure_keys):
    module, calls = ensure_keys
    assert module.PINNED == {"metrics-scrape": {"models": ["no-default-models"], "allowed_routes": ["/metrics"]},
                             **{alias: {"models": models} for alias, models in AGENT_KEYS.items()}}
    line = module.ensure({"alias": "metrics-scrape", "key": "sk-test-scrape-0000000000",
                          "models": ["no-default-models"], "allowed_routes": ["/metrics"]})
    assert line == "metrics-scrape: created (models: no-default-models, routes: /metrics)"
    [(_, _, _), (method, path, spec)] = calls
    assert (method, path) == ("POST", "/key/generate")
    assert spec["models"] == ["no-default-models"] and spec["allowed_routes"] == ["/metrics"]
    assert "sk-test-scrape" not in line


@pytest.mark.parametrize("entry", [
    {"models": []},
    {"models": ["no-default-models"]},
    {"models": ["no-default-models", "agents-main"], "allowed_routes": ["/metrics"]},
    {"models": ["no-default-models"], "allowed_routes": ["/metrics", "/v1/chat/completions"]},
    {"allowed_routes": ["/metrics"]},
])
def test_an_other_scrape_key_entry_is_refused_before_any_call(ensure_keys, entry):
    module, calls = ensure_keys
    with pytest.raises(RuntimeError, match="refused"):
        module.ensure({"alias": "metrics-scrape", "key": "sk-test-scrape-0000000000", **entry})
    assert calls == []


def test_the_other_keys_keep_their_form(ensure_keys):
    module, calls = ensure_keys
    line = module.ensure({"alias": "agents-main", "key": "sk-test-main-000000000000",
                          "models": ["agents-main", "agents-main-embeddings"]})
    assert line == "agents-main: created (models: agents-main, agents-main-embeddings)"
    assert "allowed_routes" not in calls[-1][2]


def test_an_other_key_with_no_models_keeps_its_form(ensure_keys):
    """Only an agent alias takes its models from PINNED: an entry of another
    alias with no model list still sends an empty list (each model)."""
    module, calls = ensure_keys
    line = module.ensure({"alias": "agents-main", "key": "sk-test-main-000000000000"})
    assert line == "agents-main: created (models: all)"
    assert calls[-1][2]["models"] == []


@pytest.mark.parametrize("alias", sorted(AGENT_KEYS))
@pytest.mark.parametrize("models", [[], ["agents-main"], ["agents-coordinator"], ["agents-main", "agents-finance"],
                                    None])
def test_an_agent_key_with_other_names_is_refused_before_any_call(ensure_keys, alias, models):
    """An agent entry that lists models (null included) must list those of
    PINNED; leaving the field out is the other case, below."""
    module, calls = ensure_keys
    entry = {"alias": alias, "key": "sk-test-agent-000000000000", "models": models}
    with pytest.raises(RuntimeError, match="refused"):
        module.ensure(entry)
    assert calls == []
    line = module.ensure({**entry, "models": AGENT_KEYS[alias]})
    assert line == f"{alias}: created (models: {', '.join(AGENT_KEYS[alias])})"


@pytest.mark.parametrize("alias", sorted(AGENT_KEYS))
@pytest.mark.parametrize("status", [404, 200])
def test_an_agent_key_with_no_models_takes_the_models_of_pinned(ensure_keys, monkeypatch, alias, status):
    """keys.json may hold only the alias and the key of an agent (effort
    0012): ensure() sends the models of PINNED, on a new key and on an
    update, and changes neither the entry nor PINNED."""
    module, _ = ensure_keys
    calls = []

    def fake(method, path, body=None):
        calls.append((method, path, body))
        return (status, {}) if method == "GET" else (200, {})

    monkeypatch.setattr(module, "call", fake)
    entry = {"alias": alias, "key": "sk-test-agent-000000000000"}
    line = module.ensure(entry)
    verb, path_of_verb = ("updated", "/key/update") if status == 200 else ("created", "/key/generate")
    assert line == f"{alias}: {verb} (models: {', '.join(AGENT_KEYS[alias])})"
    [(_, _, _), (method, path, spec)] = calls
    assert (method, path) == ("POST", path_of_verb)
    assert spec["models"] == AGENT_KEYS[alias]
    assert spec["models"] is not module.PINNED[alias]["models"]
    assert entry == {"alias": alias, "key": "sk-test-agent-000000000000"}
    assert module.PINNED[alias]["models"] == AGENT_KEYS[alias]
    assert "sk-test-agent" not in line


def test_the_names_of_the_agents_of_the_household_and_infra():
    """Each name of an agent key is in the config; the model name of the
    coordinator is the bridge entry of main, of health and infra their own
    entry with their own bridge key (the model bridge holds the same values),
    and each embeddings name the model of the other embeddings names."""
    parsed = config()
    entries = {entry["model_name"]: entry["litellm_params"] for entry in parsed["model_list"]}
    alias = parsed["router_settings"]["model_group_alias"]
    for names in AGENT_KEYS.values():
        assert set(names) <= set(entries) | set(alias)
    assert alias["agents-coordinator"] == "claude-opus-bridge-main"
    assert alias["agents-finance"] == "claude-opus-bridge-finance"
    env = {item["name"]: item["valueFrom"]["secretKeyRef"] for item in
           yaml.safe_load(HELMRELEASE.read_text())["spec"]["values"]["controllers"]["litellm"]["containers"]["app"]["env"]
           if "valueFrom" in item and item["name"].startswith("BRIDGE_KEY_")}
    for domain in ("health", "infra"):
        entry = entries[alias[f"agents-{domain}"]]
        assert alias[f"agents-{domain}"] == f"claude-opus-bridge-{domain}"
        assert entry == {**entries["claude-opus-bridge-main"], "api_key": f"os.environ/BRIDGE_KEY_{domain.upper()}"}
        assert env[f"BRIDGE_KEY_{domain.upper()}"] == {"name": f"litellm-bridge-key-{domain}", "key": f"BRIDGE_KEY_{domain.upper()}"}
    for name in ("agents-coordinator-embeddings", "agents-health-embeddings", "agents-infra-embeddings"):
        assert entries[name] == entries["agents-finance-embeddings"]
    # Each bridge key of the config is in the model bridge too: five keys.
    assert len({value["api_key"] for value in entries.values() if "model-bridge" in value.get("api_base", "")}) == 5


def test_the_second_model_of_the_infra_agent_is_bedrock_and_not_its_default():
    """agents-infra-bedrock is the Bedrock entry under a name of its own, which
    only the infra key lists; it is not a trust domain. The agent starts each
    session on agents-infra (the bridge), and its model policy allows the two
    names only, so a person picks Bedrock for one session."""
    parsed = config()
    entries = {entry["model_name"]: entry["litellm_params"] for entry in parsed["model_list"]}
    assert entries["agents-infra-bedrock"] == entries["claude-opus-bedrock"]
    assert "agents-infra-bedrock" not in parsed["router_settings"]["model_group_alias"]
    assert [alias for alias, names in AGENT_KEYS.items() if "agents-infra-bedrock" in names] == ["agents-infra"]
    agent = json.loads(INFRA_AGENT.read_text())
    allowed = ["litellm/agents-infra", "litellm/agents-infra-bedrock", "litellm/claude-haiku-bridge-infra",
               "litellm/claude-sonnet-bridge-infra", "litellm/agents-infra-haiku-bedrock",
               "litellm/agents-infra-sonnet-bedrock"]
    for scope in (agent["agents"]["defaults"], agent["agents"]["entries"]["infra"]):
        assert scope["model"] == {"primary": "litellm/agents-infra"}
        assert scope["modelPolicy"] == {"allow": allowed}
    models = [model["id"] for model in agent["models"]["providers"]["litellm"]["models"]]
    assert models == ["agents-infra", "agents-infra-bedrock", "claude-haiku-bridge-infra", "claude-sonnet-bridge-infra",
                      "agents-infra-haiku-bedrock", "agents-infra-sonnet-bedrock"]


def test_the_recall_models_of_the_infra_agent_are_on_the_bridge_with_bedrock_as_the_backup():
    """Active memory of infra recalls on each eligible turn (mode always) on
    Haiku on the model bridge (the Claude plan, the bridge key of infra).
    Sonnet on the bridge, and both on Bedrock, are there to switch to with one
    line. Only the infra key lists the four; none is a trust domain."""
    parsed = config()
    entries = {entry["model_name"]: entry["litellm_params"] for entry in parsed["model_list"]}
    bridge = entries["claude-opus-bridge-infra"]
    assert entries["claude-haiku-bridge-infra"] == {**bridge, "model": "anthropic/claude-haiku-5-5"}
    assert entries["claude-sonnet-bridge-infra"] == {**bridge, "model": "anthropic/claude-sonnet-5-5"}
    assert entries["agents-infra-haiku-bedrock"] == {"model": "bedrock/invoke/us.anthropic.claude-haiku-5-5",
                                                     "aws_region_name": "us-east-1"}
    assert entries["agents-infra-sonnet-bedrock"] == {"model": "bedrock/invoke/us.anthropic.claude-sonnet-5-5",
                                                      "aws_region_name": "us-east-1"}
    for name in ("claude-haiku-bridge-infra", "claude-sonnet-bridge-infra", "agents-infra-haiku-bedrock",
                 "agents-infra-sonnet-bedrock"):
        assert name not in parsed["router_settings"]["model_group_alias"]
        assert [alias for alias, names in AGENT_KEYS.items() if name in names] == ["agents-infra"]
    agent = json.loads(INFRA_AGENT.read_text())
    recall = agent["plugins"]["entries"]["active-memory"]["config"]
    assert recall["mode"] == "always"
    assert recall["model"] == "litellm/claude-haiku-bridge-infra"
    assert recall["agents"] == ["infra"]
    assert recall["allowedChatTypes"] == ["direct"]
    assert "thinking" not in recall


@pytest.mark.parametrize("domain", ["main", "finance"])
def test_the_recall_models_of_main_and_finance_are_on_the_bridge_of_their_domain(domain):
    """Like infra: Haiku and Sonnet on the model bridge with the bridge key of
    the trust domain, and the same two on Bedrock as the backup. None is a name
    of model_group_alias (not a trust domain)."""
    parsed = config()
    entries = {entry["model_name"]: entry["litellm_params"] for entry in parsed["model_list"]}
    bridge = entries[f"claude-opus-bridge-{domain}"]
    for model in ("haiku", "sonnet"):
        assert entries[f"claude-{model}-bridge-{domain}"] == {**bridge, "model": f"anthropic/claude-{model}-5-5"}
        assert entries[f"agents-{domain}-{model}-bedrock"] == {
            "model": f"bedrock/invoke/us.anthropic.claude-{model}-5-5", "aws_region_name": "us-east-1"}
        for name in (f"claude-{model}-bridge-{domain}", f"agents-{domain}-{model}-bedrock"):
            assert name not in parsed["router_settings"]["model_group_alias"]


def test_the_household_recalls_on_the_bridge_of_the_coordinator_with_its_own_bedrock_backup():
    """The household is one trust domain with one active-memory config for the
    coordinator and its finance agent: recall on claude-haiku-bridge-main, the
    bridge of the coordinator, and agents-household-*-bedrock as the backup."""
    parsed = config()
    entries = {entry["model_name"]: entry["litellm_params"] for entry in parsed["model_list"]}
    for model in ("haiku", "sonnet"):
        assert entries[f"agents-household-{model}-bedrock"] == {
            "model": f"bedrock/invoke/us.anthropic.claude-{model}-5-5", "aws_region_name": "us-east-1"}
        assert f"agents-household-{model}-bedrock" not in parsed["router_settings"]["model_group_alias"]
    household = json.loads((ROOT / "kubernetes/apps/ai/agents/household/agent/config/openclaw.json").read_text())
    assert household["plugins"]["entries"]["active-memory"]["config"]["model"] == "litellm/claude-haiku-bridge-main"
    for key in ("agents-coordinator", "agents-household-finance"):
        assert {"claude-haiku-bridge-main", "agents-household-haiku-bedrock"} <= set(AGENT_KEYS[key])


def test_the_check_calls_each_model_name_of_the_config():
    module = load(KEY_CHECK_SCRIPT, "key_check_under_test")
    parsed = config()
    names = {entry["model_name"] for entry in parsed["model_list"]}
    names |= set(parsed["router_settings"]["model_group_alias"])
    assert set(module.model_names(CONFIGMAP.read_text())) == names
    assert len(names) >= 10
    assert module.alias_targets(CONFIGMAP.read_text()) == parsed["router_settings"]["model_group_alias"]


def own_names(models):
    """The names a key may call: its list, and each alias of an entry of its list."""
    targets = config()["router_settings"]["model_group_alias"]
    return set(models) | {name for name, entry in targets.items() if entry in models}


class Gateway(http.server.BaseHTTPRequestHandler):
    """A fake gateway: `answers` maps a model name to a status; each call is
    recorded with its key and body."""

    answers: ClassVar[dict] = {}
    seen: ClassVar[list] = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Gateway.seen.append((self.path, self.headers["Authorization"], body))
        status = Gateway.answers.get(body["model"], 403)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"echo": self.headers["Authorization"]}).encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    Gateway.answers, Gateway.seen = {}, []
    (tmp_path / "token").write_text("sk-test-scrape-0123456789abcdef\n")
    monkeypatch.setenv("LITELLM_URL", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("CONFIG_FILE", str(CONFIGMAP))
    monkeypatch.setenv("KEY_FILE", str(tmp_path / "token"))
    yield load(KEY_CHECK_SCRIPT, "key_check_under_test")
    server.shutdown()


@pytest.fixture
def agent_gateway(gateway, tmp_path, monkeypatch):
    """The fake gateway, and a key list with a test key for each agent key."""
    entries = [{"alias": "agents-main", "key": "sk-test-main-0000", "models": ["agents-main"]}]
    entries += [{"alias": alias, "key": f"sk-test-{alias}-0000", "models": models} for alias, models in AGENT_KEYS.items()]
    (tmp_path / "keys.json").write_text(json.dumps(entries))
    monkeypatch.setattr(gateway, "AGENT_KEYS_FILE", str(tmp_path / "keys.json"))
    monkeypatch.setattr(gateway, "AGENT_KEYS", list(AGENT_KEYS))
    return gateway


def test_each_agent_key_is_sent_to_each_name_but_its_own(agent_gateway, capsys):
    assert agent_gateway.main() == 0
    out = capsys.readouterr().out
    names = set(agent_gateway.model_names(CONFIGMAP.read_text())) | {"no-default-models"}
    sent = {}
    for _, key, body in Gateway.seen:
        sent.setdefault(key.removeprefix("Bearer "), set()).add(body["model"])
    assert sent.pop("sk-test-scrape-0123456789abcdef") == names
    assert sent == {f"sk-test-{alias}-0000": names - own_names(models) for alias, models in AGENT_KEYS.items()}
    assert "sk-test" not in out
    lines = [json.loads(line) for line in out.splitlines()]
    assert {line["key"] for line in lines[:-1]} == {"metrics-scrape", *AGENT_KEYS}
    assert lines[-1]["result"] == "ok" and lines[-1]["keys"] == 5


def test_an_alias_of_an_own_entry_is_not_called_and_another_alias_is(agent_gateway, tmp_path, monkeypatch):
    """agents-lab points at an entry that the key agents-infra lists: the gateway
    answers 200, and that is right. The same alias on an entry the key does not
    list is called, and an answer of 200 fails the check."""
    key = "Bearer sk-test-agents-infra-0000"
    line = "        agents-lab: claude-haiku-bridge-infra"
    text = CONFIGMAP.read_text()
    assert text.count(line) == 1 and "claude-haiku-bridge-infra" in AGENT_KEYS["agents-infra"]
    assert agent_gateway.main() == 0
    assert "agents-lab" not in {body["model"] for _, sent, body in Gateway.seen if sent == key}
    moved = tmp_path / "config.yaml"
    moved.write_text(text.replace(line, "        agents-lab: agents-lab-haiku-bedrock"))
    monkeypatch.setattr(agent_gateway, "CONFIG_FILE", str(moved))
    Gateway.seen = []
    assert agent_gateway.main() == 0
    assert "agents-lab" in {body["model"] for _, sent, body in Gateway.seen if sent == key}
    Gateway.answers = {"agents-lab": 200}
    assert agent_gateway.main() == 1


def test_an_agent_key_that_may_call_another_name_fails_the_check(agent_gateway, capsys):
    Gateway.answers = {"agents-infra": 200}
    assert agent_gateway.main() == 1
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    failed = [(line["key"], line["name"]) for line in lines if line.get("result") == "failed" and "name" in line]
    assert sorted(failed) == sorted([("metrics-scrape", "agents-infra"), ("agents-coordinator", "agents-infra"),
                                     ("agents-household-finance", "agents-infra"), ("agents-health", "agents-infra")])


@pytest.mark.parametrize("missing", ["agents-health", "file"])
def test_an_agent_key_with_no_entry_fails_the_check_before_any_call(agent_gateway, capsys, monkeypatch, tmp_path,
                                                                    missing):
    if missing == "file":
        monkeypatch.setattr(agent_gateway, "AGENT_KEYS_FILE", str(tmp_path / "no-such-file"))
    else:
        entries = [e for e in json.loads((tmp_path / "keys.json").read_text()) if e["alias"] != missing]
        (tmp_path / "keys.json").write_text(json.dumps(entries))
    assert agent_gateway.main() == 1
    assert Gateway.seen == []
    assert json.loads(capsys.readouterr().out)["result"] == "failed"


def sent_names():
    """The names that each key was sent to, by key value."""
    sent = {}
    for _, key, body in Gateway.seen:
        sent.setdefault(key.removeprefix("Bearer "), set()).add(body["model"])
    return sent


def rewrite_keys(tmp_path, change):
    """Write the key list of the test again, each entry through change()."""
    entries = json.loads((tmp_path / "keys.json").read_text())
    (tmp_path / "keys.json").write_text(json.dumps([change(entry) for entry in entries]))


@pytest.mark.parametrize("bare", [sorted(AGENT_KEYS), ["agents-infra"]])
def test_an_agent_key_with_no_models_takes_the_names_of_pinned(agent_gateway, capsys, tmp_path, bare):
    """keys.json may hold only the alias and the key of an agent (effort
    0012): the check takes the names of that key from PINNED of
    ensure_keys.py, as the sidecar does, and sends the same calls."""
    rewrite_keys(tmp_path, lambda e: {"alias": e["alias"], "key": e["key"]} if e["alias"] in bare else e)
    assert agent_gateway.main() == 0
    out = capsys.readouterr().out
    names = set(agent_gateway.model_names(CONFIGMAP.read_text())) | {"no-default-models"}
    sent = sent_names()
    assert sent.pop("sk-test-scrape-0123456789abcdef") == names
    assert sent == {f"sk-test-{alias}-0000": names - own_names(own) for alias, own in AGENT_KEYS.items()}
    assert "sk-test" not in out
    assert json.loads(out.splitlines()[-1])["result"] == "ok"


def test_the_check_takes_the_names_of_pinned_and_copies_none(gateway):
    pins = load(ENSURE_KEYS, "ensure_keys_pins")
    assert gateway.pinned_models() == {alias: pins.PINNED[alias]["models"] for alias in pins.AGENT_KEYS}
    assert gateway.pinned_models() == AGENT_KEYS
    text = KEY_CHECK_SCRIPT.read_text()
    assert not [name for own in AGENT_KEYS.values() for name in own if f'"{name}"' in text]


@pytest.mark.parametrize("alias", sorted(AGENT_KEYS))
@pytest.mark.parametrize("other", ["fewer", "more", "reversed", "another", "empty", "null"])
def test_an_agent_key_that_lists_other_names_than_pinned_fails_before_any_call(agent_gateway, capsys, tmp_path,
                                                                             alias, other):
    """An agent entry that lists models must list those of PINNED, in order, as
    the sidecar asks (it refuses the entry, so the gateway does not hold that
    key): the check fails before any call, and names the alias."""
    pinned = AGENT_KEYS[alias]
    models = {"fewer": pinned[:-1], "more": [*pinned, "agents-main"], "reversed": pinned[::-1],
              "another": ["agents-main"], "empty": [], "null": None}[other]
    rewrite_keys(tmp_path, lambda e: {**e, "models": models} if e["alias"] == alias else e)
    assert agent_gateway.main() == 1
    assert Gateway.seen == []
    line = json.loads(capsys.readouterr().out)
    assert line["result"] == "failed" and line["detail"].startswith(f"{alias}: ")
    assert "sk-test" not in line["detail"]


@pytest.mark.parametrize("models", [["agents-main"], None])
def test_an_alias_that_pinned_does_not_name_keeps_the_names_of_its_entry(agent_gateway, capsys, monkeypatch,
                                                                       tmp_path, models):
    """Only the aliases of PINNED take their names from ensure_keys.py. Another
    alias given to the check keeps the model list of its entry, and fails with
    none, as before; the key of the scrape keeps its own calls."""
    monkeypatch.setattr(agent_gateway, "AGENT_KEYS", [*AGENT_KEYS, "agents-main"])
    if models is None:
        rewrite_keys(tmp_path, lambda e: {"alias": e["alias"], "key": e["key"]} if e["alias"] == "agents-main" else e)
        assert agent_gateway.main() == 1
        assert Gateway.seen == []
        assert json.loads(capsys.readouterr().out)["detail"] == "agents-main: no entry with a key and its names"
        return
    assert agent_gateway.main() == 0
    names = set(agent_gateway.model_names(CONFIGMAP.read_text())) | {"no-default-models"}
    sent = sent_names()
    assert sent.pop("sk-test-scrape-0123456789abcdef") == names
    assert sent.pop("sk-test-main-0000") == names - own_names(models)
    assert sent == {f"sk-test-{alias}-0000": names - own_names(own) for alias, own in AGENT_KEYS.items()}


def test_the_check_fails_before_any_call_when_pinned_can_not_be_read(agent_gateway, capsys, monkeypatch,
                                                                   tmp_path):
    monkeypatch.setattr(agent_gateway, "ENSURE_KEYS_FILE", str(tmp_path / "no-such-file.py"))
    assert agent_gateway.main() == 1
    assert Gateway.seen == []
    assert json.loads(capsys.readouterr().out)["result"] == "failed"


def test_the_check_passes_when_each_call_is_refused(gateway, capsys):
    assert gateway.main() == 0
    out = capsys.readouterr().out
    names = set(gateway.model_names(CONFIGMAP.read_text())) | {"no-default-models"}
    assert {body["model"] for _, _, body in Gateway.seen} == names
    for path, key, body in Gateway.seen:
        assert path == "/v1/chat/completions"
        assert key == "Bearer sk-test-scrape-0123456789abcdef"
        assert body["messages"] == [{"role": "user", "content": "ping"}] and body["max_tokens"] == 1
    assert "sk-test-scrape" not in out
    assert json.loads(out.splitlines()[-1])["result"] == "ok"


@pytest.mark.parametrize("status", [200, 401, 400, 500, 429])
def test_the_check_fails_on_any_other_answer(gateway, capsys, status):
    Gateway.answers = {"agents-main": status}
    assert gateway.main() == 1
    out = capsys.readouterr().out
    assert "sk-test-scrape" not in out
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line["name"] for line in lines if line.get("result") == "failed" and "name" in line] == ["agents-main"]
    assert lines[-1]["result"] == "failed"


def test_the_check_fails_with_no_gateway(gateway, capsys, monkeypatch):
    monkeypatch.setattr(gateway, "URL", "http://127.0.0.1:9")
    assert gateway.main() == 1
    assert "sk-test-scrape" not in capsys.readouterr().out


def test_the_cronjob_reads_the_key_the_config_and_the_script(monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    [job] = [doc for doc in yaml.safe_load_all(KEY_CHECK.read_text()) if doc]
    assert job["kind"] == "CronJob" and job["metadata"]["name"] == "litellm-key-check"
    pod = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    volumes = {volume["name"]: volume for volume in pod["volumes"]}
    assert volumes["key"]["secret"]["secretName"] == "litellm-metrics-scrape"
    assert volumes["config"]["configMap"]["name"] == "litellm-config"
    generated = {item["name"]: item["files"] for item in yaml.safe_load(KUSTOMIZATION.read_text())["configMapGenerator"]}
    assert volumes["scripts"]["configMap"]["name"] in generated
    assert generated[volumes["scripts"]["configMap"]["name"]] == ["key_check.py=./scripts/key_check.py",
                                                                     "ensure_keys.py=./scripts/ensure_keys.py"]
    [container] = pod["containers"]
    assert container["command"] == ["python3", "/scripts/key_check.py"]
    env = {item["name"]: item.get("value") for item in container["env"]}
    assert env["KEY_FILE"] == "/key/token" and env["CONFIG_FILE"] == "/config/config.yaml"
    # The keys are files, never an environment variable.
    assert not any("valueFrom" in item for item in container["env"])
    # The agent keys: one file for each alias that ensure_keys.py pins, each
    # from a Secret of its own.
    assert volumes["agent-keys"]["projected"] == {"defaultMode": 0o440, "sources": [
        {"secret": {"name": f"litellm-key-{alias}", "items": [{"key": "key", "path": alias}]}} for alias in AGENT_KEYS]}
    assert env["AGENT_KEYS_DIR"] == "/agent-keys"
    assert env["AGENT_KEYS"].split(",") == list(load(ENSURE_KEYS, "ensure_keys_pins").AGENT_KEYS) == list(AGENT_KEYS)
    mounts = {mount["name"]: mount for mount in container["volumeMounts"]}
    assert mounts["agent-keys"] == {"name": "agent-keys", "mountPath": "/agent-keys", "readOnly": True}
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["fsGroup"] == 65534
