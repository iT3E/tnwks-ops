"""The one run that measures the models for the ski planner
(docs/apps/ski-planner.md, "The test of the models").

- Its key lists the local names and one hosted name, and the script refuses any
  other list.
- Only its pod reaches the gateway, at the address of the cluster-settings.
- It never starts by itself.
"""

import json
import re
import sys
import urllib.error
from datetime import date
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SKI = ROOT / "kubernetes/apps/ski-planner"
APP = SKI / "summary-test/app"
NAME = "ski-planner-summary-test"
LOCAL = {"gemma3:12b", "llama3.1:8b", "qwen3:8b"}
# Only while the app has one user. It goes out before a second person uses the app.
HOSTED = "claude-sonnet-bridge-infra"
LISTED = LOCAL | {HOSTED}


def load(path, name):
    loader = SourceFileLoader(name, str(path))
    module = module_from_spec(spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


@pytest.fixture
def run(monkeypatch, tmp_path):
    module = load(APP / "scripts/run.py", "summary_test_run")
    monkeypatch.setenv("SUMMARY_MODEL_URL", "http://gateway:4000")
    monkeypatch.setenv("SUMMARY_MODEL_KEY", "test-value")
    monkeypatch.setattr(module, "OUT", tmp_path)
    return module


def cronjob():
    return yaml.safe_load((APP / "cronjob.yaml").read_text())


def policies():
    return [d for d in yaml.safe_load_all((SKI / "networkpolicy.yaml").read_text()) if d]


KEYS = ROOT / "kubernetes/apps/ai/litellm/app/scripts/ensure_keys.py"
TARGETS = ROOT / "kubernetes/apps/ai/agents/infra/agent/config/seal-targets.yaml"
MADE = "0123456789abcdef" * 4  # the form of the made value, and no key


def target():
    listed = yaml.safe_load(TARGETS.read_text())["targets"]
    (found,) = [t for t in listed if t["name"] == "model-key-ski-planner"]
    return found


def key_folder(folder, keys, **values):
    """A key folder with one file for each alias, as the sidecar has it."""
    for alias in keys.DECLARED:
        (folder / alias).write_text(values.get(alias.replace("-", "_"), "other-value"))
    entries, errors = keys.folder_entries(str(folder))
    return {e["alias"]: e["key"] for e in entries}, errors


def container_env(secrets):
    """The env of the test container as Kubernetes builds it: in the order of the
    list, and $(NAME) only for a name that stands before it."""
    out = {}
    (container,) = cronjob()["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    for item in container["env"]:
        if "value" in item:
            out[item["name"]] = re.sub(r"\$\((\w+)\)", lambda m: out.get(m[1], m[0]), item["value"])
        else:
            ref = item["valueFrom"]["secretKeyRef"]
            assert not ref.get("optional")
            out[item["name"]] = secrets[ref["name"], ref["key"]]
    return out


def test_both_sides_build_the_same_key(monkeypatch, tmp_path):
    """The seal writes one value into two files. LiteLLM takes only a key that starts
    with sk-, so each side puts the same text in front."""
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    keys = load(KEYS, "ensure_keys_same")
    gateway, app = target()["copies"]
    # The file of the first copy is the file of the alias in the key folder.
    values = yaml.safe_load((ROOT / "kubernetes/apps/ai/litellm/app/helmrelease.yaml").read_text())
    sources = values["spec"]["values"]["persistence"]["keys"]["volumeSpec"]["projected"]["sources"]
    (source,) = [s["secret"] for s in sources if s["secret"]["name"] == gateway["secret"]]
    assert source["items"] == [{"key": gateway["key"], "path": "ski-planner"}]
    found, errors = key_folder(tmp_path, keys, ski_planner=MADE)
    env = container_env({(app["secret"], app["key"]): MADE})
    assert not errors
    assert found["ski-planner"] == env["SUMMARY_MODEL_KEY"] == "sk-ski-planner-" + MADE


def test_the_files_are_those_of_the_seal_target():
    for copy in target()["copies"]:
        path = ROOT / copy["path"]
        assert f"./{path.name}" in yaml.safe_load((path.parent / "kustomization.yaml").read_text())["resources"]


def test_no_other_alias_gets_the_prefix(monkeypatch, tmp_path):
    """LiteLLM still refuses a wrong value of any other alias."""
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    keys = load(KEYS, "ensure_keys_other")
    found, _ = key_folder(tmp_path, keys)
    assert {a for a, key in found.items() if key != "other-value"} == {"ski-planner"}
    # An empty file is still no key: the prefix alone must never be one.
    for empty in ("", " \n"):
        found, errors = key_folder(tmp_path, keys, ski_planner=empty)
        assert "ski-planner" not in found
        assert errors == ["ski-planner: refused, the key file is empty"]


@pytest.mark.parametrize("status", [200, 400])
def test_no_log_line_of_the_sidecar_has_the_value(monkeypatch, tmp_path, capsys, status):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    monkeypatch.setenv("KEYS_DIR", str(tmp_path))
    keys = load(KEYS, "ensure_keys_log")
    key_folder(tmp_path, keys, ski_planner=MADE)
    sent = []

    def call(method, path, body=None):
        if path == "/key/generate":
            sent.append(body["key"])
            return status, {"detail": f"refused. Received: {body['key'][:4]}****{body['key'][-4:]}"}
        return (200, {"keys": []}) if path.startswith("/key/list") else (404, {})

    monkeypatch.setattr(keys, "call", call)
    keys.run_once()
    out = capsys.readouterr().out
    assert "sk-ski-planner-" + MADE in sent
    assert "ski-planner: " in out
    assert MADE[-4:] not in out and MADE[:8] not in out


def test_the_key_lists_the_local_models_and_one_hosted_name(run, monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    keys = load(ROOT / "kubernetes/apps/ai/litellm/app/scripts/ensure_keys.py", "ensure_keys_ski")
    assert keys.DECLARED["ski-planner"] == {"models": sorted(LISTED)}
    assert len(run.MODELS) == len(LISTED) and set(run.MODELS) == LISTED
    config = yaml.safe_load((ROOT / "kubernetes/apps/ai/litellm/app/configmap.yaml").read_text())
    entries = yaml.safe_load(config["data"]["config.yaml"])["model_list"]
    backend = {e["model_name"]: e["litellm_params"] for e in entries if e["model_name"] in LISTED}
    assert set(backend) == LISTED
    hosted = backend.pop(HOSTED)
    assert hosted["api_base"] == "http://model-bridge.ai.svc.cluster.local:8080"
    # At the usage limit of the plan the gateway sends no second request.
    assert hosted["num_retries"] == 0
    for params in backend.values():
        assert params["model"].startswith("ollama_chat/") and params["api_base"] == "$" + "{OLLAMA_BASE_URL}"


def one_run_at_most(spec):
    """Suspended, or one minute of the one day that RUN_DAY names."""
    job = spec["jobTemplate"]["spec"]
    pod = job["template"]["spec"]
    day = next(e["value"] for e in pod["containers"][0]["env"] if e["name"] == "RUN_DAY")
    assert spec["concurrencyPolicy"] == "Forbid" and spec["startingDeadlineSeconds"] <= 600
    assert job["backoffLimit"] == 0 and pod["restartPolicy"] == "Never"
    if spec["suspend"] is not True:
        minute, hour, dom, month, weekday = spec["schedule"].split()
        assert minute.isdigit() and hour.isdigit() and weekday == "*"
        one = date.fromisoformat(day)
        assert (int(dom), int(month)) == (one.day, one.month)


def test_it_starts_one_time_at_most():
    one_run_at_most(cronjob()["spec"])


@pytest.mark.parametrize(("schedule", "day", "good"), [
    ("7 14 31 1 *", "2027-01-31", True), ("7 14 31 1 *", "", False), ("7 14 30 1 *", "2027-01-31", False),
    ("7 * 31 1 *", "2027-01-31", False), ("7 14 * * *", "2027-01-31", False), ("7,9 14 31 1 *", "2027-01-31", False),
])
def test_a_start_by_git_names_one_minute_of_one_day(schedule, day, good):
    spec = cronjob()["spec"]
    spec.update(suspend=False, schedule=schedule)
    env = spec["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["env"]
    next(e for e in env if e["name"] == "RUN_DAY")["value"] = day
    if good:
        one_run_at_most(spec)
    else:
        with pytest.raises((AssertionError, ValueError)):
            one_run_at_most(spec)


def test_another_day_asks_nothing(run, monkeypatch, capsys):
    monkeypatch.setenv("RUN_DAY", "2027-01-31")
    monkeypatch.setattr(run, "today", lambda: "2028-01-31")
    monkeypatch.setattr(run, "names_of_the_key", lambda url, key: pytest.fail("the gateway was asked"))
    assert run.main() == 1
    assert "reason=other-day" in capsys.readouterr().out
    monkeypatch.setattr(run, "today", lambda: "2027-01-31")
    monkeypatch.setattr(run, "names_of_the_key", lambda url, key: set())
    assert run.main() == 1
    assert "reason=other-models" in capsys.readouterr().out


def test_only_its_pod_reaches_the_gateway():
    labels = cronjob()["spec"]["jobTemplate"]["spec"]["template"]["metadata"]["labels"]
    assert labels == {"app.kubernetes.io/name": NAME}
    settings = yaml.safe_load((ROOT / "kubernetes/clusters/wsl-02/cluster-settings.yaml").read_text())
    host, port = settings["data"]["LITELLM_URL"].removeprefix("http://").split(":")
    with_gateway = [p for p in policies() if any("toCIDR" in rule for rule in p["spec"].get("egress", []))]
    assert [p["metadata"]["name"] for p in with_gateway] == [NAME]
    assert with_gateway[0]["spec"] == {
        "endpointSelector": {"matchLabels": labels},
        "egress": [{"toCIDR": [host + "/32"], "toPorts": [{"ports": [{"port": port, "protocol": "TCP"}]}]}],
    }


@pytest.mark.parametrize("names", [
    LISTED | {"claude-sonnet"}, LISTED | {"agents-infra-sonnet-bedrock"},
    LISTED | {"claude-haiku-bridge-infra"}, LOCAL, LOCAL | {"claude-opus-bridge-infra"}, set(),
])
def test_a_key_with_any_other_list_asks_nothing(run, monkeypatch, capsys, names):
    monkeypatch.setattr(run, "names_of_the_key", lambda url, key: names)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: pytest.fail("a model was asked"))
    assert run.main() == 1
    assert "reason=other-models" in capsys.readouterr().out


def test_no_key_ends_and_says_nothing_secret(run, monkeypatch, capsys):
    def refuse(url, key):
        raise urllib.error.HTTPError(url, 401, key, {}, None)

    monkeypatch.setattr(run, "names_of_the_key", refuse)
    now = iter(range(0, 10_000, 100))
    assert run.wait_for_the_key("http://gateway:4000", "test-value", lambda: next(now), lambda s: None) is None
    out = capsys.readouterr().out
    assert "reason=no-key last=http_401" in out
    assert "test-value" not in out and "gateway" not in out


@pytest.mark.parametrize(("codes", "expect"), [
    ((0, 1, 1, 0), 0), ((0, 1, 1, 3), 0), ((0, 2, 0, 0), 1), ((0, 1, 1, 2), 1), ((0, 1, -9, 3), 1),
])
def test_each_model_runs_and_the_keys_come_last(run, monkeypatch, capsys, codes, expect):
    asked = []

    def fake(command, env, check):
        folder = Path(command[-1])
        folder.mkdir(parents=True)
        (folder / "readings.md").write_text("A: text\n")
        (folder / "key.json").write_text(json.dumps({"case": "answer-key"}))
        asked.append(env["SUMMARY_MODEL"])
        assert command[:3] == [sys.executable, "-m", "ski_planner.summary_eval"]
        return type("Done", (), {"returncode": codes[len(asked) - 1]})

    monkeypatch.setattr(run, "names_of_the_key", lambda url, key: LISTED)
    monkeypatch.setattr(run.subprocess, "run", fake)
    assert run.main() == expect
    out = capsys.readouterr().out
    assert asked == list(run.MODELS)
    assert out.rindex("A: text") < out.index("answer-key")
    words = {0: "passed", 1: "not-passed", 3: "limit-reached"}
    last = " ".join(f"{m}={words.get(c, 'did-not-run')}" for m, c in zip(run.MODELS, codes, strict=True))
    assert out.splitlines()[-1] == "summary-test result=" + last
    assert "test-value" not in out
