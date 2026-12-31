"""The one run that measures the local models for the ski planner
(docs/apps/ski-planner.md, "The test of the local models").

- Its key lists the local names only, and the script refuses any other list.
- Only its pod reaches the gateway, at the address of the cluster-settings.
- It never starts by itself.
"""

import json
import sys
import urllib.error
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


def test_the_key_lists_the_local_models_only(run, monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    keys = load(ROOT / "kubernetes/apps/ai/litellm/app/scripts/ensure_keys.py", "ensure_keys_ski")
    assert keys.DECLARED["ski-planner"] == {"models": sorted(LOCAL)}
    assert set(run.MODELS) == LOCAL
    config = yaml.safe_load((ROOT / "kubernetes/apps/ai/litellm/app/configmap.yaml").read_text())
    entries = yaml.safe_load(config["data"]["config.yaml"])["model_list"]
    backend = {e["model_name"]: e["litellm_params"] for e in entries if e["model_name"] in LOCAL}
    assert set(backend) == LOCAL
    for params in backend.values():
        assert params["model"].startswith("ollama_chat/") and params["api_base"] == "$" + "{OLLAMA_BASE_URL}"


def test_it_never_starts_by_itself():
    spec = cronjob()["spec"]
    assert spec["suspend"] is True
    assert spec["jobTemplate"]["spec"]["backoffLimit"] == 0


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


def test_a_key_with_another_model_asks_nothing(run, monkeypatch, capsys):
    monkeypatch.setattr(run, "names_of_the_key", lambda url, key: LOCAL | {"claude-sonnet"})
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


@pytest.mark.parametrize(("codes", "expect"), [((0, 1, 1), 0), ((0, 2, 0), 1)])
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

    monkeypatch.setattr(run, "names_of_the_key", lambda url, key: LOCAL)
    monkeypatch.setattr(run.subprocess, "run", fake)
    assert run.main() == expect
    out = capsys.readouterr().out
    assert asked == list(run.MODELS)
    assert out.rindex("A: text") < out.index("answer-key")
    assert "test-value" not in out
