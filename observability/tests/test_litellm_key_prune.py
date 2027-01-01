"""The retire step of the agent keys of LiteLLM (scripts/ensure_keys.py,
prune()).

A new value of an agent key in keys.json (the aliases of AGENT_KEYS: the
household and infra trust domains of effort 0007) makes a new key, and the
old key must stop working: ensure_keys.py deletes each other key with that
alias once the key of the file is in LiteLLM.

- On a fake API: the other keys of the alias are deleted by their tokens
  (the SHA-256 of the key), before ensure() makes the new key (LiteLLM
  takes one key for each alias); an entry with no key value is refused
  before any call, and nothing is deleted when the list fails; an
  alias that is not an agent key is never listed or deleted; the log names
  the alias and a count, never a key or a token.
- On a throwaway LiteLLM of the pinned image, with its own Postgres: the
  file with key A, then the file with key B. After the second run key A is
  refused and key B reads its own info, a key of another alias that the
  file does not name still reads its own, and a file with no value for the
  alias makes and deletes nothing. The lab needs Docker: without it the
  test is skipped, except in CI, where it fails.
"""

import hashlib
import importlib.util
import json
import secrets
import subprocess
import time
import uuid
from pathlib import Path

import pytest
import yaml
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/litellm/app"
ENSURE_KEYS = APP / "scripts/ensure_keys.py"
HELMRELEASE = APP / "helmrelease.yaml"
INFRA = ["agents-infra", "agents-infra-embeddings", "agents-infra-bedrock", "claude-haiku-bridge-infra",
         "claude-sonnet-bridge-infra", "agents-infra-haiku-bedrock", "agents-infra-sonnet-bedrock",
         "voice-stt", "voice-tts", "voice-tts-elevenlabs", "gpt-realtime-2.1"]


def load(monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    spec = importlib.util.spec_from_file_location("ensure_keys_prune", ENSURE_KEYS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def token(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class FakeApi:
    """The list and delete calls of LiteLLM, from a table of keys."""

    def __init__(self, keys: dict[str, str], list_status: int = 200):
        self.keys = dict(keys)  # token: alias
        self.list_status = list_status
        self.calls: list[tuple] = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET" and path.startswith("/key/list?"):
            if self.list_status != 200:
                return self.list_status, {}
            return 200, {"keys": [{"token": t, "key_alias": a} for t, a in self.keys.items()]}
        if method == "POST" and path == "/key/delete":
            for t in body["keys"]:
                self.keys.pop(t, None)
            return 200, {"deleted_keys": body["keys"]}
        return 404, {}


def test_the_other_keys_of_an_agent_alias_are_deleted(monkeypatch):
    module = load(monkeypatch)
    new, old, older = "sk-test-new-" + "0" * 20, "sk-test-old-" + "1" * 20, "sk-test-older-" + "2" * 20
    api = FakeApi({token(new): "agents-infra", token(old): "agents-infra", token(older): "agents-infra",
                   token("sk-other"): "agents-health", token("sk-scrape"): "metrics-scrape"})
    monkeypatch.setattr(module, "call", api)
    line = module.prune({"alias": "agents-infra", "key": new, "models": INFRA})
    assert line == "agents-infra: deleted 2 other key(s)"
    assert set(api.keys) == {token(new), token("sk-other"), token("sk-scrape")}
    (_, _, body) = api.calls[-1]
    assert sorted(body["keys"]) == sorted([token(old), token(older)])
    for secret in (new, old, older, token(new), token(old)):
        assert secret not in line
    assert module.prune({"alias": "agents-infra", "key": new, "models": INFRA}) == "agents-infra: no other key"


@pytest.mark.parametrize("key", [None, "", "   "])
def test_an_entry_with_no_key_value_deletes_nothing(monkeypatch, key):
    module = load(monkeypatch)
    api = FakeApi({token("sk-test-only"): "agents-infra"})
    monkeypatch.setattr(module, "call", api)
    entry = {"alias": "agents-infra", "models": INFRA}
    if key is not None:
        entry["key"] = key
    with pytest.raises(RuntimeError, match="nothing deleted"):
        module.prune(entry)
    assert api.calls == []
    assert api.keys == {token("sk-test-only"): "agents-infra"}


def test_nothing_is_deleted_when_the_list_fails(monkeypatch):
    module = load(monkeypatch)
    api = FakeApi({token("sk-test-a"): "agents-infra"}, list_status=500)
    monkeypatch.setattr(module, "call", api)
    with pytest.raises(RuntimeError, match="nothing deleted"):
        module.prune({"alias": "agents-infra", "key": "sk-test-b", "models": INFRA})
    assert [c[0] for c in api.calls] == ["GET"]


def test_a_new_value_deletes_each_key_of_the_alias(monkeypatch):
    """The key of the file is not in LiteLLM yet: each key of the alias
    goes, and ensure() then makes the new one."""
    module = load(monkeypatch)
    api = FakeApi({token("sk-test-a"): "agents-infra", token("sk-test-h"): "agents-health"})
    monkeypatch.setattr(module, "call", api)
    assert module.prune({"alias": "agents-infra", "key": "sk-test-b", "models": INFRA}) == (
        "agents-infra: deleted 1 other key(s)")
    assert api.keys == {token("sk-test-h"): "agents-health"}


@pytest.mark.parametrize("alias", ["agents-main", "agents-finance", "transcriber", "metrics-scrape"])
def test_an_alias_that_is_not_an_agent_key_is_never_listed(monkeypatch, alias):
    module = load(monkeypatch)
    api = FakeApi({token("sk-test-a"): alias, token("sk-test-b"): alias})
    monkeypatch.setattr(module, "call", api)
    assert module.prune({"alias": alias, "key": "sk-test-a"}) == ""
    assert api.calls == []


def test_the_aliases_are_the_four_agent_keys(monkeypatch):
    module = load(monkeypatch)
    assert sorted(module.AGENT_KEYS) == ["agents-coordinator", "agents-health", "agents-household-finance",
                                         "agents-infra"]


def test_a_run_makes_the_key_then_retires_the_others(monkeypatch, tmp_path, capsys):
    """run_once: prune() first (LiteLLM takes one key for each alias), then
    ensure(), one line each; a refused entry fails the run, and the next
    entries still run."""
    module = load(monkeypatch)
    new, old = "sk-test-new-" + "3" * 20, "sk-test-old-" + "4" * 20
    api = FakeApi({token(old): "agents-infra"})

    def call(method, path, body=None):
        if path.startswith("/key/info"):
            return (200, {}) if token(path.split("key=", 1)[1]) in api.keys else (404, {})
        if path == "/key/generate":
            api.keys[token(body["key"])] = body["key_alias"]
            return 200, {}
        return api(method, path, body)

    monkeypatch.setattr(module, "call", call)
    keys = tmp_path / "keys.json"
    keys.write_text(json.dumps([{"alias": "agents-infra", "key": new, "models": INFRA},
                                {"alias": "agents-health", "key": "", "models": ["agents-health",
                                                                                 "agents-health-embeddings"]},
                                {"alias": "transcriber", "key": "sk-test-transcriber", "models": ["x"]}]))
    monkeypatch.setattr(module, "KEYS_FILE", str(keys))
    assert module.run_once() is False
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["agents-infra: deleted 1 other key(s)",
                       ("agents-infra: created (models: agents-infra, agents-infra-embeddings, agents-infra-bedrock, "
                        "claude-haiku-bridge-infra, claude-sonnet-bridge-infra, agents-infra-haiku-bedrock, "
                        "agents-infra-sonnet-bedrock, voice-stt, voice-tts, voice-tts-elevenlabs, gpt-realtime-2.1)")]
    assert out[2] == "ERROR agents-health: no key value in the file, nothing deleted"
    assert out[-1] == "transcriber: created (models: x)"
    assert set(api.keys) == {token(new), token("sk-test-transcriber")}
    assert token(old) not in api.keys
    for secret in (new, old):
        assert all(secret not in line for line in out)


# The lab: the pinned LiteLLM image with a Postgres of its own, on a network
# of its own. ensure_keys.py runs in the LiteLLM container, as the sidecar
# does, one pass at a time.

POSTGRES = "docker.io/library/postgres:17.6-alpine"


def litellm_image() -> str:
    values = yaml.safe_load(HELMRELEASE.read_text())["spec"]["values"]
    image = values["controllers"]["litellm"]["containers"]["ensure-keys"]["image"]
    return f"{image['repository']}:{image['tag']}"


ONE_PASS = r'''
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("ensure_keys", "/scripts/ensure_keys.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.wait_ready()
sys.exit(0 if m.run_once() else 1)
'''

STATUS = r'''
import sys, urllib.request, urllib.error
url, bearer = sys.argv[1], sys.argv[2]
req = urllib.request.Request(url, headers={"Authorization": "Bearer " + bearer})
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        print(r.status)
except urllib.error.HTTPError as e:
    print(e.code)
'''


@pytest.fixture(scope="module")
def lab():
    tool = docker()
    work = scratch()
    (work / "scripts").mkdir()
    (work / "scripts/ensure_keys.py").write_text(ENSURE_KEYS.read_text())
    (work / "keys").mkdir()
    for path in [work / "scripts", work / "keys", work / "scripts/ensure_keys.py"]:
        path.chmod(0o755 if path.is_dir() else 0o644)
    tag = uuid.uuid4().hex[:8]
    net, db, app = f"keyprune-{tag}", f"keyprune-db-{tag}", f"keyprune-app-{tag}"
    master, password = "sk-" + secrets.token_hex(16), secrets.token_hex(16)

    def sh(*args, check=True):
        result = subprocess.run([tool, *args], capture_output=True, text=True, timeout=600, check=False)
        assert not check or result.returncode == 0, (result.stdout + result.stderr)[-4000:]
        return result

    try:
        sh("network", "create", net)
        sh("run", "-d", "--name", db, "--network", net, "-e", f"POSTGRES_PASSWORD={password}",
           "-e", "POSTGRES_DB=litellm", POSTGRES)
        sh("run", "-d", "--name", app, "--network", net,
           "-e", f"DATABASE_URL=postgresql://postgres:{password}@{db}:5432/litellm",
           "-e", f"LITELLM_MASTER_KEY={master}", "-e", "STORE_MODEL_IN_DB=False",
           "-v", f"{work / 'scripts'}:/scripts:ro", "-v", f"{work / 'keys'}:/keys:ro",
           litellm_image(), "--port", "4000")
        end = time.monotonic() + 600
        while time.monotonic() < end:
            got = sh("exec", app, "python3", "-c", STATUS, "http://127.0.0.1:4000/health/readiness", master,
                     check=False)
            if got.stdout.strip() == "200":
                break
            time.sleep(3)
        else:
            raise AssertionError("LiteLLM never became ready: " + sh("logs", app, check=False).stderr[-3000:])
        yield {"sh": sh, "app": app, "work": work, "master": master}
    finally:
        for name in (app, db):
            sh("rm", "-f", name, check=False)
        sh("network", "rm", net, check=False)


def one_pass(lab, entries: list[dict]):
    (lab["work"] / "keys/keys.json").write_text(json.dumps(entries))
    (lab["work"] / "keys/keys.json").chmod(0o644)
    return lab["sh"]("exec", "-e", f"LITELLM_MASTER_KEY={lab['master']}", "-e", "KEYS_FILE=/keys/keys.json",
                     lab["app"], "python3", "-c", ONE_PASS, check=False)


def status(lab, path: str, bearer: str) -> str:
    return lab["sh"]("exec", lab["app"], "python3", "-c", STATUS, "http://127.0.0.1:4000" + path, bearer,
                     check=False).stdout.strip()


def test_a_new_value_retires_the_old_key_on_the_pinned_litellm(lab):
    a, b = "sk-" + secrets.token_hex(20), "sk-" + secrets.token_hex(20)
    first = one_pass(lab, [{"alias": "agents-infra", "key": a, "models": INFRA}])
    assert first.returncode == 0, first.stdout + first.stderr
    assert status(lab, "/key/info", a) == "200"
    # A key of another alias, made outside the file: left alone.
    other = "sk-" + secrets.token_hex(20)
    made = lab["sh"]("exec", lab["app"], "python3", "-c", r'''
import json, sys, urllib.request
req = urllib.request.Request("http://127.0.0.1:4000/key/generate", method="POST",
    data=json.dumps({"key": sys.argv[2], "key_alias": "transcriber", "models": ["x"]}).encode(),
    headers={"Authorization": "Bearer " + sys.argv[1], "Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=10).status)
''', lab["master"], other, check=False)
    assert made.stdout.strip() == "200", made.stderr[-2000:]
    second = one_pass(lab, [{"alias": "agents-infra", "key": b, "models": INFRA}])
    assert second.returncode == 0, second.stdout + second.stderr
    assert "agents-infra: deleted 1 other key(s)" in second.stdout
    for secret in (a, b, other):
        assert secret not in second.stdout + second.stderr
    assert status(lab, "/key/info", a) in ("401", "403")
    assert status(lab, "/key/info", b) == "200"
    assert status(lab, "/key/info", other) == "200"
    # A file with no value for the alias makes and deletes nothing.
    third = one_pass(lab, [{"alias": "agents-infra", "key": "", "models": INFRA}])
    assert third.returncode != 0
    assert "ERROR agents-infra: no key value in the file, nothing deleted" in third.stdout
    assert status(lab, "/key/info", b) == "200"


def test_the_key_folder_keeps_each_key_of_keys_json_on_the_pinned_litellm(lab, monkeypatch):
    """The move from keys.json to the key folder with the same values: each
    key is updated, none is deleted or made new, and each one still works."""
    module = load(monkeypatch)
    declared, prefixes = module.DECLARED, module.PREFIXES
    values = {alias: prefixes.get(alias, "sk-") + secrets.token_hex(20) for alias in declared}
    # The test above leaves a key with this alias.
    lab["sh"]("exec", lab["app"], "python3", "-c", r'''
import json, sys, urllib.request
req = urllib.request.Request("http://127.0.0.1:4000/key/delete", method="POST",
    data=json.dumps({"key_aliases": ["transcriber"]}).encode(),
    headers={"Authorization": "Bearer " + sys.argv[1], "Content-Type": "application/json"})
urllib.request.urlopen(req, timeout=10)
''', lab["master"], check=False)
    first = one_pass(lab, [{"alias": alias, "key": values[alias], **fields} for alias, fields in declared.items()])
    assert first.returncode == 0, first.stdout + first.stderr
    folder = lab["work"] / "keys/folder"
    folder.mkdir()
    folder.chmod(0o755)
    for alias, value in values.items():
        # The file of a made value has no prefix: the script puts it in front.
        (folder / alias).write_text(value.removeprefix(prefixes.get(alias, "")))
        (folder / alias).chmod(0o644)
    second = lab["sh"]("exec", "-e", f"LITELLM_MASTER_KEY={lab['master']}", "-e", "KEYS_DIR=/keys/folder",
                       lab["app"], "python3", "-c", ONE_PASS, check=False)
    assert second.returncode == 0, second.stdout + second.stderr
    assert second.stdout.count(": updated (") == len(declared)
    assert "created" not in second.stdout
    assert "deleted" not in second.stdout
    for alias, value in values.items():
        assert value.removeprefix(prefixes.get(alias, "")) not in second.stdout + second.stderr
        # The key of the scrape may call /metrics only.
        if alias != "metrics-scrape":
            assert status(lab, "/key/info", value) == "200", alias


def test_a_run_with_no_model_list_makes_the_agent_key_with_the_pinned_models(monkeypatch, tmp_path, capsys):
    """keys.json may hold only the alias and the key of an agent (effort
    0012): the run retires the other keys and makes the key with the models
    of PINNED."""
    module = load(monkeypatch)
    new, old = "sk-test-new-" + "5" * 20, "sk-test-old-" + "6" * 20
    api = FakeApi({token(old): "agents-infra"})
    sent = []

    def call(method, path, body=None):
        if path.startswith("/key/info"):
            return (200, {}) if token(path.split("key=", 1)[1]) in api.keys else (404, {})
        if path == "/key/generate":
            sent.append(body)
            api.keys[token(body["key"])] = body["key_alias"]
            return 200, {}
        return api(method, path, body)

    monkeypatch.setattr(module, "call", call)
    keys = tmp_path / "keys.json"
    keys.write_text(json.dumps([{"alias": "agents-infra", "key": new}]))
    monkeypatch.setattr(module, "KEYS_FILE", str(keys))
    assert module.run_once() is True
    out = capsys.readouterr().out.splitlines()
    assert out == ["agents-infra: deleted 1 other key(s)",
                   "agents-infra: created (models: " + ", ".join(INFRA) + ")"]
    assert [body["models"] for body in sent] == [INFRA]
    assert set(api.keys) == {token(new)}
    assert all(new not in line and old not in line for line in out)
