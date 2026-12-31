"""One Secret for each value of the model gateway and the model bridge
(docs/apps/litellm.md, "Secrets").

- COPIES is the list of the files. Each file of it is in git with the names of
  the list and is a resource of its Kustomization, and each consumer reads
  exactly those Secrets and data keys. No other Secret file is a resource, so a
  file with several values does not come back.
- The ensure-keys sidecar and the daily key check read a folder with one file
  for each alias, and take each other field from DECLARED or PINNED.
"""

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
LITELLM = ROOT / "kubernetes/apps/ai/litellm/app"
BRIDGE = ROOT / "kubernetes/apps/ai/model-bridge/app"
DOMAINS = ("main", "finance", "workflows", "health", "infra")
ALIASES = ("agents-coordinator", "agents-finance", "agents-health", "agents-household-finance", "agents-infra",
           "agents-lab", "agents-main", "agents-pilot", "agents-workflows", "ski-planner",
           "transcriber")

# Each file: (app folder, file, Secret, data key).
COPIES = (
    *((LITELLM, f"secret-key-{a}.sops.yaml", f"litellm-key-{a}", "key") for a in ALIASES),
    *((LITELLM, f"secret-bridge-key-{d}.sops.yaml", f"litellm-bridge-key-{d}", f"BRIDGE_KEY_{d.upper()}")
      for d in DOMAINS),
    (LITELLM, "secret-master-key.sops.yaml", "litellm-master-key", "LITELLM_MASTER_KEY"),
    (LITELLM, "secret-database.sops.yaml", "litellm-database", "DATABASE_PASSWORD"),
    (LITELLM, "secret-openai.sops.yaml", "litellm-openai", "OPENAI_API_KEY"),
    (LITELLM, "secret-elevenlabs.sops.yaml", "litellm-elevenlabs", "ELEVENLABS_API_KEY"),
    (BRIDGE, "secret-oauth.sops.yaml", "model-bridge-oauth", "CLAUDE_CODE_OAUTH_TOKEN"),
    *((BRIDGE, f"secret-key-{d}.sops.yaml", f"model-bridge-key-{d}", f"BRIDGE_KEY_{d.upper()}") for d in DOMAINS),
)
# The other Secret files of an app: the key of the scrape, and the certificate
# of Roles Anywhere with its ARNs.
OTHER = {LITELLM: {"secret-metrics-scrape.sops.yaml", "secret-roles-anywhere.sops.yaml"}, BRIDGE: set()}


def load(path, name):
    loader = SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


@pytest.fixture
def ensure_keys(monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    return load(LITELLM / "scripts/ensure_keys.py", "ensure_keys_folder")


# --- The list and its readers.

def copies(app: Path) -> set[tuple[str, str]]:
    """(Secret, data key) of the files of one app."""
    return {(name, key) for folder, _, name, key in COPIES if folder == app}


def env_refs(containers) -> set[tuple[str, str]]:
    return {(item["valueFrom"]["secretKeyRef"]["name"], item["valueFrom"]["secretKeyRef"]["key"])
            for container in containers for item in container.get("env", []) if "secretKeyRef" in item.get("valueFrom", {})}


def key_files(projected) -> dict[str, tuple[str, str]]:
    """The file name in the folder to its Secret and data key."""
    return {item["path"]: (source["secret"]["name"], item["key"])
            for source in projected["sources"] for item in source["secret"]["items"]}


def test_the_list_has_one_path_and_one_secret_for_each_value():
    paths, names = {(app, file) for app, file, _, _ in COPIES}, {name for _, _, name, _ in COPIES}
    assert len(paths) == len(names) == len(COPIES) == 26


@pytest.mark.parametrize("app", [LITELLM, BRIDGE], ids=["litellm", "model-bridge"])
def test_the_secret_files_of_an_app_are_the_ones_of_the_list(app):
    resources = yaml.safe_load((app / "kustomization.yaml").read_text())["resources"]
    wanted = {file for folder, file, _, _ in COPIES if folder == app} | OTHER[app]
    assert sorted(r for r in resources if r.endswith(".sops.yaml")) == sorted(f"./{file}" for file in wanted)
    assert {path.name for path in app.glob("*.sops.yaml")} == wanted


def test_litellm_reads_the_secrets_of_the_list(ensure_keys):
    values = yaml.safe_load((LITELLM / "helmrelease.yaml").read_text())["spec"]["values"]
    containers = values["controllers"]["litellm"]["containers"]
    projected = values["persistence"]["keys"]["volumeSpec"]["projected"]
    files = key_files(projected)
    assert set(files) == set(ensure_keys.DECLARED)
    assert all(files[alias] == (f"litellm-key-{alias}", "key") for alias in ALIASES)
    assert files["metrics-scrape"] == ("litellm-metrics-scrape", "token")
    assert projected["defaultMode"] == 0o400
    read = env_refs(containers.values()) | set(files.values())
    assert read == copies(LITELLM) | {("litellm-metrics-scrape", "token")}
    env = {item["name"]: item.get("value") for item in containers["ensure-keys"]["env"]}
    assert env["KEYS_DIR"] == "/keys"
    assert "KEYS_FILE" not in env


def test_the_bridge_reads_the_secrets_of_the_list():
    spec = yaml.safe_load((BRIDGE / "deployment.yaml").read_text())["spec"]["template"]["spec"]
    (container,) = spec["containers"]
    assert "envFrom" not in container
    assert env_refs([container]) == copies(BRIDGE)
    for item in container["env"]:
        if "secretKeyRef" in item.get("valueFrom", {}):
            assert item["name"] == item["valueFrom"]["secretKeyRef"]["key"]


def test_the_daily_key_check_reads_the_keys_of_its_aliases():
    docs = [d for d in yaml.safe_load_all((LITELLM / "key-check.yaml").read_text()) if d]
    spec = next(d for d in docs if d["kind"] == "CronJob")["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    env = {item["name"]: item["value"] for item in spec["containers"][0]["env"]}
    volume = next(v for v in spec["volumes"] if v["name"] == "agent-keys")
    assert env["AGENT_KEYS_DIR"] == "/agent-keys"
    assert key_files(volume["projected"]) == {a: (f"litellm-key-{a}", "key") for a in env["AGENT_KEYS"].split(",")}


def test_a_file_in_git_has_the_names_of_the_list():
    for app, file, name, key in COPIES:
        whole = yaml.safe_load((app / file).read_text())
        assert whole["metadata"]["name"] == name
        assert whole["metadata"]["namespace"] == "ai"
        assert list({**whole.get("data", {}), **whole.get("stringData", {})}) == [key]


# --- The key folder.

def folder(tmp_path, module) -> Path:
    """The folder as Kubernetes mounts it: links into a dated folder."""
    keys = tmp_path / "keys"
    (keys / "..2026_12_28").mkdir(parents=True)
    (keys / "..data").symlink_to("..2026_12_28")
    for alias in module.DECLARED:
        (keys / "..data" / alias).write_text(f"sk-test-{alias}-0000\n")
        (keys / alias).symlink_to(f"..data/{alias}")
    return keys


def passes(module, monkeypatch, keys: Path) -> tuple[bool, dict]:
    sent = {}

    def fake(method, path, body=None):
        if path == "/key/generate":
            sent[body["key_alias"]] = body
        return (200, {"keys": []}) if path.startswith("/key/list") else (404 if method == "GET" else 200, {})

    monkeypatch.setattr(module, "KEYS_DIR", str(keys))
    monkeypatch.setattr(module, "call", fake)
    return module.run_once(), sent


def test_the_sidecar_makes_each_key_of_the_folder(ensure_keys, monkeypatch, tmp_path, capsys):
    ok, sent = passes(ensure_keys, monkeypatch, folder(tmp_path, ensure_keys))
    assert ok
    assert set(sent) == set(ensure_keys.DECLARED)
    for alias, fields in ensure_keys.DECLARED.items():
        assert fields["models"], "an empty list lets the key call each model"
        # Only the alias with a made value gets a prefix.
        front = "sk-ski-planner-" if alias == "ski-planner" else ""
        assert sent[alias] == {"key": f"{front}sk-test-{alias}-0000", "key_alias": alias,
                               "metadata": {"managed_by": "tnwks-ops"}, **fields}
    assert "sk-test" not in capsys.readouterr().out


@pytest.mark.parametrize(("change", "error"), [
    (lambda keys: (keys / "unknown").write_text("sk-test-unknown-0000"), "unknown: refused"),
    (lambda keys: (keys / "transcriber").unlink(), "transcriber: the key file can not be read"),
    (lambda keys: (keys / "..data/transcriber").write_text(" \n"), "transcriber: refused, the key file is empty"),
])
def test_a_wrong_file_is_an_error_and_the_other_keys_go_on(ensure_keys, monkeypatch, tmp_path, capsys, change, error):
    keys = folder(tmp_path, ensure_keys)
    change(keys)
    ok, sent = passes(ensure_keys, monkeypatch, keys)
    out = capsys.readouterr().out
    assert not ok
    assert f"ERROR {error}" in out
    assert "unknown" not in sent
    assert set(ensure_keys.DECLARED) - set(sent) <= {"transcriber"}
    assert "sk-test" not in out


def test_the_key_check_reads_the_folder(ensure_keys, monkeypatch, tmp_path):
    check = load(LITELLM / "scripts/key_check.py", "key_check_folder")
    keys = folder(tmp_path, ensure_keys)
    monkeypatch.setattr(check, "AGENT_KEYS_DIR", str(keys))
    monkeypatch.setattr(check, "AGENT_KEYS", list(ensure_keys.AGENT_KEYS))
    assert check.agent_keys() == {a: (f"sk-test-{a}-0000", m) for a, m in ensure_keys.AGENT_KEYS.items()}
    (keys / "agents-infra").unlink()
    assert check.agent_keys() == "the key list can not be read"
