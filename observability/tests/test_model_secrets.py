"""One Secret for each value of the model gateway and the model bridge
(docs/apps/litellm.md, "Secrets"), and the script that makes their files.

- COPIES of bin/split-model-secrets is the list of the copies. Each file of it
  is a resource of its Kustomization, and each consumer reads exactly those
  Secrets and data keys. A file that is in git has the names of the list.
- The ensure-keys sidecar and the daily key check read a folder with one file
  for each alias, and take each other field from DECLARED or PINNED.
- The script runs end to end on a throwaway repository: made-up values, an age
  key of the test only, the real sops, and the rules of .sops.yaml with the
  recipients replaced. It handles entries with and without model lists, prints
  no value, leaves no plain value on disk, and leaves no file after a failure.
  Not covered: the KMS recipient, because CI has no access to that key.
"""

import importlib.util
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import urllib.error
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest
import yaml
from test_write_guard_seal import download, pinned

ROOT = Path(__file__).resolve().parents[2]
LITELLM = ROOT / "kubernetes/apps/ai/litellm/app"
BRIDGE = ROOT / "kubernetes/apps/ai/model-bridge/app"
SCRIPT = ROOT / "bin/split-model-secrets"


def load(path, name):
    loader = SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


split = load(SCRIPT, "split_model_secrets")


@pytest.fixture
def ensure_keys(monkeypatch):
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-test-master-not-a-key")
    return load(LITELLM / "scripts/ensure_keys.py", "ensure_keys_folder")


# --- The list and its readers.

def copies(app: str) -> dict[tuple[str, str], str]:
    """(Secret, data key) to the path, for the files of one app."""
    return {(name, key): path for path, name, key, _, _ in split.COPIES if path.startswith(app)}


def env_refs(containers) -> set[tuple[str, str]]:
    return {(item["valueFrom"]["secretKeyRef"]["name"], item["valueFrom"]["secretKeyRef"]["key"])
            for container in containers for item in container.get("env", []) if "secretKeyRef" in item.get("valueFrom", {})}


def key_files(projected) -> dict[str, tuple[str, str]]:
    """The file name in the folder to its Secret and data key."""
    return {item["path"]: (source["secret"]["name"], item["key"])
            for source in projected["sources"] for item in source["secret"]["items"]}


def test_the_list_has_one_path_and_one_secret_for_each_value():
    paths, names = [c[0] for c in split.COPIES], [c[1] for c in split.COPIES]
    assert len(set(paths)) == len(set(names)) == len(split.COPIES) == 25
    assert all(re.fullmatch(r"kubernetes/[a-z/-]+\.sops\.yaml", path) for path in paths)
    assert len({(c[3], c[4]) for c in split.COPIES}) == 25


@pytest.mark.parametrize("app", [LITELLM, BRIDGE], ids=["litellm", "model-bridge"])
def test_each_file_of_the_list_is_a_resource_of_its_app(app):
    resources = yaml.safe_load((app / "kustomization.yaml").read_text())["resources"]
    folder = str(app.relative_to(ROOT))
    wanted = {"./" + path.removeprefix(folder + "/") for path in copies(folder).values()}
    assert wanted <= set(resources)
    assert len(resources) == len(set(resources))


def test_litellm_reads_the_secrets_of_the_list(ensure_keys):
    values = yaml.safe_load((LITELLM / "helmrelease.yaml").read_text())["spec"]["values"]
    containers = values["controllers"]["litellm"]["containers"]
    projected = values["persistence"]["keys"]["volumeSpec"]["projected"]
    files = key_files(projected)
    assert set(files) == set(ensure_keys.DECLARED)
    assert all(files[alias] == (f"litellm-key-{alias}", "key") for alias in split.ALIASES)
    assert files["metrics-scrape"] == ("litellm-metrics-scrape", "token")
    assert projected["defaultMode"] == 0o400
    read = env_refs(containers.values()) | set(files.values())
    assert read == set(copies(split.LITELLM)) | {("litellm-metrics-scrape", "token")}
    env = {item["name"]: item.get("value") for item in containers["ensure-keys"]["env"]}
    assert env["KEYS_DIR"] == "/keys"
    assert "KEYS_FILE" not in env


def test_the_bridge_reads_the_secrets_of_the_list():
    spec = yaml.safe_load((BRIDGE / "deployment.yaml").read_text())["spec"]["template"]["spec"]
    (container,) = spec["containers"]
    assert "envFrom" not in container
    assert env_refs([container]) == set(copies(split.BRIDGE))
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
    for path, name, key, _, _ in split.COPIES:
        if (ROOT / path).exists():
            whole = yaml.safe_load((ROOT / path).read_text())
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
        assert sent[alias] == {"key": f"sk-test-{alias}-0000", "key_alias": alias,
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


# --- The script, end to end.

@pytest.fixture(scope="module")
def tools(tmp_path_factory) -> dict[str, str]:
    """The pinned sops on a PATH of the test, and an age key of the test."""
    home = tmp_path_factory.mktemp("tools")
    try:
        version = pinned("SOPS_VERSION")
        (home / "sops").write_bytes(download(f"https://github.com/getsops/sops/releases/download/{version}/"
                                             f"sops-{version}.linux.amd64", pinned("SOPS_SHA256")))
        version = pinned("AGE_VERSION")
        with tarfile.open(fileobj=io.BytesIO(download(
                f"https://github.com/FiloSottile/age/releases/download/{version}/age-{version}-linux-amd64.tar.gz",
                pinned("AGE_SHA256")))) as tar:
            (home / "age-keygen").write_bytes(tar.extractfile("age/age-keygen").read())
    except urllib.error.URLError:
        if os.environ.get("CI"):
            raise
        pytest.skip("no route to the release of sops")
    for name in ("sops", "age-keygen"):
        (home / name).chmod(0o755)
    key = home / "key.txt"
    subprocess.run([home / "age-keygen", "-o", key], check=True, capture_output=True)
    recipient = subprocess.run([home / "age-keygen", "-y", key], check=True, capture_output=True, text=True)
    return {"path": f"{home}:{os.environ['PATH']}", "key": str(key), "recipient": recipient.stdout.strip()}


class Repo:
    """A throwaway repository with the shared files and made-up values."""

    def __init__(self, root: Path, tools: dict[str, str], module):
        self.root, self.tools, self.declared = root / "repo", tools, module.DECLARED
        (root / "tmp").mkdir()
        self.env = {"PATH": tools["path"], "HOME": str(root), "TMPDIR": str(root / "tmp"),
                    "SOPS_AGE_KEY_FILE": tools["key"], "GIT_CONFIG_GLOBAL": "/dev/null"}
        for path in ("bin/sops", "bin/split-model-secrets", split.ENSURE_KEYS):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, self.root / path)
        (self.root / split.BRIDGE).mkdir(parents=True)
        # The rules of the repository, with the key of the test in place of
        # each recipient. The file holds no KMS key then.
        rules = re.sub(r"(?m)^ +kms: .*\n", "", (ROOT / ".sops.yaml").read_text())
        (self.root / ".sops.yaml").write_text(re.sub(r"age1[a-z0-9]{50,}", tools["recipient"], rules))
        # A quote, a backslash, a colon and a letter outside ASCII too.
        self.values = {(source, name): f"sk-{secrets.token_hex(20)}" + "\"\\: #\u00e9'"
                       for _, _, _, source, name in split.COPIES}
        self.scrape = f"sk-{secrets.token_hex(20)}"

    def entries(self, models: bool) -> list[dict]:
        keys = {name: value for (source, name), value in self.values.items() if source == split.KEY_LIST}
        keys["metrics-scrape"] = self.scrape
        return [{"alias": a, "key": k, **(self.declared[a] if models else {})} for a, k in keys.items()]

    def write(self, path: str, name: str, data: dict) -> None:
        plain = yaml.safe_dump({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": "ai"},
                                "type": "Opaque", "stringData": data})
        done = subprocess.run(["sops", "encrypt", "--filename-override", path, "--input-type", "yaml",
                               "--output-type", "yaml", "/dev/stdin"], input=plain, cwd=self.root, env=self.env,
                              capture_output=True, text=True, check=True)
        (self.root / path).write_text(done.stdout)

    def shared(self, entries: list[dict], scrape: str | None = None) -> None:
        self.write(split.KEY_LIST, "litellm-keys", {"keys.json": json.dumps(entries)})
        for source, name in ((split.LITELLM_SHARED, "litellm-secret"), (split.BRIDGE_SHARED, "model-bridge-secret")):
            self.write(source, name, {n: v for (s, n), v in self.values.items() if s == source})
        self.write(split.SCRAPE, "litellm-metrics-scrape", {"token": scrape or self.scrape})
        for args in (["init", "-q", "-b", "agent/test"], ["add", "-A"],
                     ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "t"]):
            subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True)

    def run(self) -> tuple[int, str]:
        done = subprocess.run(["bin/split-model-secrets"], cwd=self.root, env=self.env, capture_output=True,
                              text=True, check=False)
        self.no_value(done.stdout + done.stderr)
        for path in self.root.parent.rglob("*"):
            if path.is_file():
                self.no_value(path.read_bytes().decode(errors="replace"))
        assert done.stderr == ""
        return done.returncode, done.stdout

    def no_value(self, text: str) -> None:
        assert not [v for v in [*self.values.values(), self.scrape] if v[:43] in text]

    def opened(self, path: str) -> dict:
        out = subprocess.run(["sops", "decrypt", path], cwd=self.root, env=self.env, capture_output=True, text=True,
                             check=True).stdout
        return yaml.safe_load(out)

    def new_files(self) -> set[str]:
        out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=self.root, env=self.env,
                             capture_output=True, text=True, check=True).stdout
        return {line[3:] for line in out.splitlines()}


@pytest.fixture
def repo(tmp_path, tools, ensure_keys):
    return Repo(tmp_path, tools, ensure_keys)


@pytest.mark.parametrize("models", [True, False], ids=["with-model-lists", "alias-and-key-only"])
def test_the_script_makes_each_file(repo, ensure_keys, models, tmp_path_factory):
    entries = repo.entries(models)
    repo.shared(entries)
    code, out = repo.run()
    assert code == 0, out
    assert "FAIL" not in out
    assert repo.new_files() == {c[0] for c in split.COPIES}
    # Outside the folder of the repository, which the next run is checked over.
    keys = tmp_path_factory.mktemp("keys")
    for path, name, key, source, origin in split.COPIES:
        assert f"ok    {path}: {name}/{key}\n" in out
        whole = repo.opened(path)
        assert whole == {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": "ai"},
                         "type": "Opaque", "stringData": {key: repo.values[source, origin]}}
        if source == split.KEY_LIST:
            (keys / origin).write_text(whole["stringData"][key])
    # The sidecar gets the same entries from the new files as from keys.json.
    (keys / "metrics-scrape").write_text(repo.scrape)
    got, errors = ensure_keys.folder_entries(str(keys))
    assert errors == []
    assert sorted(got, key=lambda e: e["alias"]) == sorted(repo.entries(True), key=lambda e: e["alias"])
    # A second run compares, and changes nothing.
    before = {c[0]: (repo.root / c[0]).read_bytes() for c in split.COPIES}
    code, out = repo.run()
    assert code == 0, out
    assert out.count("(it was there)") == 25
    assert before == {c[0]: (repo.root / c[0]).read_bytes() for c in split.COPIES}


def wrong_models(entries):
    entries[0]["models"] = ["another-name"]


def unknown_field(entries):
    entries[0]["note"] = "x"


def unknown_alias(entries):
    entries.append({"alias": "agents-new", "key": "sk-test"})


def missing_alias(entries):
    del entries[0]


def empty_key(entries):
    entries[0]["key"] = ""


@pytest.mark.parametrize("change", [wrong_models, unknown_field, unknown_alias, missing_alias, empty_key])
def test_a_key_list_that_is_not_the_one_of_git_stops_the_script(repo, change):
    entries = repo.entries(True)
    change(entries)
    repo.shared(entries)
    code, out = repo.run()
    assert code == 1
    assert out.count("FAIL") == 1
    assert repo.new_files() == set()


def test_another_value_of_the_scrape_key_stops_the_script(repo):
    repo.shared(repo.entries(False), scrape="sk-other")
    code, out = repo.run()
    assert (code, repo.new_files()) == (1, set())
    assert "FAIL  metrics-scrape: " in out


def test_a_failure_in_the_middle_removes_the_files_of_the_run(repo):
    """A file with another value is there: the script keeps it, and removes
    the files that it made before."""
    repo.shared(repo.entries(False))
    path, name, key, _, _ = split.COPIES[12]
    repo.write(path, name, {key: "sk-another-value"})
    code, out = repo.run()
    assert code == 1
    assert out.count("FAIL") == 1
    assert f"FAIL  {path}: other than its source" in out
    assert "Removed the 12 files" in out
    assert repo.new_files() == {path}


def test_a_failed_encrypt_names_the_file_only(repo):
    """No rule for the new paths: sops refuses the first encrypt."""
    repo.shared(repo.entries(False))
    rules = repo.root / ".sops.yaml"
    rules.write_text(rules.read_text().replace("path_regex: kubernetes/.*", "path_regex: elsewhere/.*"))
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "t"],
                   cwd=repo.root, env=repo.env, check=True)
    code, out = repo.run()
    assert (code, repo.new_files()) == (1, set())
    assert f"FAIL  {split.COPIES[0][0]}: the encrypt failed" in out


def test_the_script_does_not_run_on_main(repo):
    repo.shared(repo.entries(False))
    subprocess.run(["git", "branch", "-m", "main"], cwd=repo.root, env=repo.env, check=True)
    code, out = repo.run()
    assert (code, repo.new_files()) == (1, set())
    assert "FAIL  this is main" in out
