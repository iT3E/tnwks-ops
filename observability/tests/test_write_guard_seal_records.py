"""The store of the seal records and their read by the merge check (effort 0012
of tnwks-coe, contract C9; docs/apps/write-guard.md, "The store of the records"
and "The read of the records").

- the store: a restart of the guard keeps each record and its order, a store
  that is broken or not there takes no seal and covers no file while each other
  write goes on, and the size and the age have a limit;
- the read: GET only, on a port of its own, with a bearer that is not the one
  of the seal plugin;
- the Component seal-records/, which the kustomization of the guard lists;
- the commands of the docs that make the two files of the bearer, with sops and
  a throwaway age key.
"""

from __future__ import annotations

import http.client
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import threading

import pytest
import yaml
from test_write_guard import APP, ROOT, branch_write, verdict, world  # noqa: F401
from test_write_guard_seal import (  # noqa: F401
    BEARER,
    FILES,
    HOUSE,
    INFRA,
    download,
    dummy,
    one,
    pinned,
    push,
    reason,
    record,
    sealing,
)

READER = "reader-" + "r" * 40
COMPONENT = APP.parent / "seal-records"
DAY = 24 * 3600


@pytest.fixture
def stored(sealing, tmp_path, monkeypatch):  # noqa: F811
    """The guard with a store, and a function that starts it again."""
    g, _, gh = sealing
    folder = tmp_path / "store"
    folder.mkdir()
    token = tmp_path / "read-token"
    token.write_text(READER + "\n")
    monkeypatch.setattr(g, "SEAL_STORE", str(folder / "seals.json"))
    monkeypatch.setattr(g, "SEAL_READ", "on")
    monkeypatch.setattr(g, "SEAL_READ_TOKEN_FILE", str(token))

    def start():
        guard = g.Guard()
        guard.resolve()
        return g, guard, gh

    return start, folder / "seals.json"


def numbers(world) -> list[int]:  # noqa: F811
    return [r["seq"] for r in world[1].seals.listing()]


# --- The store.

def test_a_restart_keeps_each_record_and_the_order(stored):
    start, path = stored
    first, second = ({p: dummy() for p in INFRA} for _ in range(2))
    a, b = record(first), record(second)
    guard = start()
    assert reason(guard, a) == reason(guard, b) == "accepted"
    before = guard[1].seals.listing()
    again = start()
    assert again[1].seals.listing() == before and numbers(again) == [1, 2]
    assert verdict(again, "write", push(first)) == verdict(again, "write", push(second)) == "admitted"
    # The same request gets the same answer, and the next one the next number.
    assert reason(again, a) == "accepted" and numbers(again) == [1, 2]
    assert reason(again, {**a, "action": "seal"}) == "request-id-reused"
    assert reason(again, record(FILES)) == "accepted" and numbers(again) == [1, 2, 3]
    text = path.read_text()
    assert BEARER not in text and first[INFRA[0]] not in text and "ENC[" not in text


def test_a_refused_seal_is_not_in_the_store(stored):
    start, path = stored
    guard = start()
    before = path.read_bytes()
    assert reason(guard, record({HOUSE: "x"}, "house-target")) == "approval-missing"
    assert path.read_bytes() == before and numbers(guard) == []


def closed(guard) -> None:
    """The store is broken: no seal, no sealed file, no read. Other writes go on."""
    g = guard[0]
    assert reason(guard, record(FILES)) == "seal-store"
    assert verdict(guard, "write", one(INFRA[0], "x")) == "seal-store"
    with pytest.raises(g.SealRefused) as e:
        guard[1].seals.listing()
    assert (e.value.status, e.value.reason, e.value.detail) == (503, "unavailable", "seal-store")
    assert verdict(guard, "write", branch_write()) == "admitted"


def spoil(raw: bytes, how: str) -> bytes:
    data = json.loads(raw)
    records = data["records"]
    if how == "cut":
        return raw[:-20]
    if how == "empty":
        return b""
    if how == "text":
        return b"no store"
    if how == "twice":
        records.append({**records[-1], "seq": 9})
        data["last"] = 9
    if how == "order":
        records.reverse()
    if how == "last":
        data["last"] = 1
    if how == "field":
        records[0]["extra"] = 1
    if how == "digest":
        records[0]["call"]["files"][0]["sha256"] = "x"
    if how == "version":
        data["version"] = 2
    if how == "large":
        return raw + b" " * (1024 * 1024)
    return json.dumps(data).encode()


@pytest.mark.parametrize("how", ["cut", "empty", "text", "twice", "order", "last", "field", "digest", "version",
                                 "large"])
def test_a_broken_store_is_closed_at_the_start(stored, how):
    start, path = stored
    guard = start()
    assert reason(guard, record(FILES)) == reason(guard, record(FILES)) == "accepted"
    path.write_bytes(spoil(path.read_bytes(), how))
    spoiled = path.read_bytes()
    closed(start())
    assert path.read_bytes() == spoiled, "the guard does not write over a store that it can not read"


def test_a_store_with_no_folder_is_closed(stored, monkeypatch):
    start, path = stored
    monkeypatch.setattr(start()[0], "SEAL_STORE", str(path.parent / "none" / "seals.json"))
    closed(start())


def test_a_store_that_changes_or_goes_under_the_guard_is_closed(stored):
    start, path = stored
    guard = start()
    assert reason(guard, record(FILES)) == "accepted"
    raw = path.read_bytes()
    path.unlink()
    closed(guard)
    # Closed until a restart, also when the file is there again.
    path.write_bytes(raw)
    closed(guard)
    guard = start()
    assert numbers(guard) == [1]
    other = json.loads(raw)
    other["records"] = []
    path.write_text(json.dumps(other))
    closed(guard)


def test_a_store_that_does_not_write_refuses_the_seal(stored, monkeypatch):
    start, _ = stored
    guard = start()

    def full(*_):
        raise OSError("no space")

    monkeypatch.setattr(guard[0].os, "replace", full)
    body = record(FILES)
    assert reason(guard, body) == "seal-store"
    monkeypatch.undo()
    assert guard[1].seals.broken and guard[1].seals.records == {}


def test_the_store_has_a_limit_of_records_and_of_bytes(stored, monkeypatch):
    start, path = stored
    guard = start()
    g = guard[0]
    monkeypatch.setattr(g, "SEAL_MAX_RECORDS", 3)
    for _ in range(5):
        assert reason(guard, record(FILES)) == "accepted"
    assert numbers(guard) == numbers(start()) == [3, 4, 5]
    size = len(path.read_bytes())
    monkeypatch.setattr(g, "SEAL_MAX_STORE", size - 1)
    guard[1].seals.raw = b""  # no compare with the file, which is over the new limit
    monkeypatch.setattr(guard[1].seals, "ready", lambda: True)
    assert reason(guard, record(FILES)) == "accepted"
    assert numbers(guard) == [5, 6] and len(path.read_bytes()) < size


def test_the_age_has_a_limit_and_no_record_outlives_a_newer_one(stored, monkeypatch):
    start, _ = stored
    guard = start()
    g = guard[0]
    now = g.time.time()
    # The clock goes back between two seals: the newer one has the older time.
    assert reason(guard, record(FILES)) == "accepted"
    monkeypatch.setattr(g.time, "time", lambda: now - 3 * DAY)
    assert reason(guard, record(FILES)) == "accepted"
    monkeypatch.setattr(g.time, "time", lambda: now + 5 * DAY)
    assert numbers(guard) == [1, 2]
    monkeypatch.setattr(g.time, "time", lambda: now + 7 * DAY + 60)
    assert numbers(guard) == numbers(start()) == []
    # The numbers go on after the last record is gone.
    assert reason(guard, record(FILES)) == "accepted" and numbers(guard) == [3]


# --- The read of the records.

@pytest.fixture
def reader(stored):
    guard = stored[0]()
    g = guard[0]
    server = g.http.server.ThreadingHTTPServer(("127.0.0.1", 0), g.seal_read_handler(guard[1]))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server, guard
    server.shutdown()


def fetch(server, path: str = "/seals", method: str = "GET", bearer: str | None = f"Bearer {READER}",
          body: bytes | None = None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    try:
        conn.request(method, path, body=body, headers={"Authorization": bearer} if bearer is not None else {})
        answer = conn.getresponse()
        return answer.status, json.loads(answer.read())
    finally:
        conn.close()


def test_the_read_gives_the_records_and_no_content(reader, capsys):
    server, guard = reader
    text = {HOUSE: dummy()}
    card = "11111111-2222-4333-8444-555555555555"
    body = record(text, "house-target", card=card)
    assert fetch(server) == (200, {"version": 1, "records": []})
    assert reason(guard, body) == "accepted"
    status, answer = fetch(server)
    (row,) = answer["records"]
    assert status == 200 and isinstance(row.pop("at"), int)
    assert row == {"seq": 1, **{k: body[k] for k in ("request_id", "action", "target", "card_id", "files")}}
    out = capsys.readouterr().out
    assert "step=seal-read records=1" in out and READER not in out and "ENC[" not in out


@pytest.mark.parametrize("bearer", [None, "", "Bearer", READER, f"Bearer {BEARER}", f"Bearer {READER}x"])
def test_another_bearer_reads_nothing(reader, bearer):
    assert fetch(reader[0], bearer=bearer) == (401, {"result": "refused", "reason": "bearer"})


def test_the_reader_can_not_write(reader, monkeypatch):
    server, guard = reader
    g = guard[0]
    raw = json.dumps(record(FILES)).encode()
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert fetch(server, method=method, body=raw)[0] == 405
    assert fetch(server, path="/seal")[0] == 404
    # The bearer of the reader does not open the endpoint of the plugin.
    with pytest.raises(g.SealRefused) as e:
        g.seal_bearer([f"Bearer {READER}"])
    assert e.value.status == 401
    # One token for both is no token for the read.
    monkeypatch.setattr(g, "SEAL_READ_TOKEN_FILE", g.SEAL_TOKEN_FILE)
    assert fetch(server, bearer=f"Bearer {BEARER}") == (503, {"result": "refused", "reason": "unavailable"})
    assert numbers(guard) == []


@pytest.mark.parametrize("content", [None, "", "short"])
def test_no_whole_read_token_reads_nothing(reader, tmp_path, monkeypatch, content):
    path = tmp_path / "other"
    if content is not None:
        path.write_text(content)
    monkeypatch.setattr(reader[1][0], "SEAL_READ_TOKEN_FILE", str(path))
    assert fetch(reader[0], bearer=f"Bearer {content or ''}")[0] == 503


def test_a_broken_store_gives_no_record(reader):
    server, guard = reader
    assert reason(guard, record(FILES)) == "accepted"
    with open(guard[1].seals.path, "ab") as f:
        f.write(b" ")
    assert fetch(server) == (503, {"result": "refused", "reason": "unavailable"})


# --- Off, and the process.

@pytest.mark.parametrize("seal, store, read", [("on", "", "on"), ("off", "/tmp/x", "on"), ("on", "/tmp/x", "yes")])
def test_the_read_needs_the_seal_record_and_a_store(world, monkeypatch, seal, store, read):  # noqa: F811
    g = world[0]
    for name, value in (("SEAL", seal), ("SEAL_STORE", store), ("SEAL_READ", read)):
        monkeypatch.setattr(g, name, value)
    with pytest.raises(ValueError):
        g.Guard()


def ports(count: int) -> list[int]:
    held = [socket.socket() for _ in range(count)]
    try:
        for s in held:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in held]
    finally:
        for s in held:
            s.close()


@pytest.mark.parametrize("read", ["on", "off"])
def test_the_process_opens_the_third_port_only_when_on(tmp_path, read):
    first, second, third = ports(3)
    for name, text in (("terms", "zorblax"), ("ask", ""), ("gate", ""), ("expected", "")):
        (tmp_path / name).write_text(text + "\n")
    env = {"GUARD_SEAL": "on", "PORT": str(first), "GUARD_SEAL_PORT": str(second),
           "GUARD_SEAL_READ_PORT": str(third), "GUARD_SEAL_READ": read,
           "GUARD_SEAL_STORE": str(tmp_path / "seals.json"), "GITHUB_API": "http://127.0.0.1:1",
           "PYTHONUNBUFFERED": "1", **{f"GUARD_{n.upper()}_FILE": str(tmp_path / n)
                                       for n in ("terms", "ask", "gate", "expected")}}
    process = subprocess.Popen([sys.executable, "-I", str(APP / "guard.py")], env=env, stdout=subprocess.PIPE,
                               text=True)
    try:
        for line in process.stdout:
            if f"listening={first} " in line:
                break
        with socket.socket() as s:
            assert (s.connect_ex(("127.0.0.1", third)) == 0) is (read == "on")
        # It stops at once, so that two guards never write one store.
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=10) == 0
    finally:
        process.kill()
        process.wait()


# --- The manifests.

def docs(path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def test_only_the_component_gives_the_guard_its_store_and_its_read():
    app = yaml.safe_load((APP / "kustomization.yaml").read_text())
    assert app["components"] == ["../seal-records"]
    (deployment,) = [d for d in docs(APP / "deployment.yaml") if d["kind"] == "Deployment"]
    names = {e["name"] for e in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
    assert not names & {"GUARD_SEAL_STORE", "GUARD_SEAL_READ"}


def test_the_component_mounts_the_store_and_the_token_for_the_guard_only():
    component = yaml.safe_load((COMPONENT / "kustomization.yaml").read_text())
    assert component["kind"] == "Component"
    assert "./secret-seal-read-token.sops.yaml" in component["resources"]
    assert {p["path"] for p in component["patches"]} == {"./deployment.yaml", "./service.yaml"}
    (claim,) = docs(COMPONENT / "pvc.yaml")
    assert claim["spec"]["accessModes"] == ["ReadWriteOnce"]
    (patch,) = docs(COMPONENT / "deployment.yaml")
    # One guard at a time: the old one stops before the new one starts.
    assert patch["spec"]["strategy"] == {"type": "RollingUpdate",
                                         "rollingUpdate": {"maxSurge": 0, "maxUnavailable": 1}}
    pod = patch["spec"]["template"]["spec"]
    (guard,) = pod["containers"]
    assert guard["name"] == "guard"
    env = {e["name"]: e["value"] for e in guard["env"]}
    assert env == {"GUARD_SEAL_STORE": "/var/lib/write-guard/seals.json", "GUARD_SEAL_READ": "on"}
    volumes = {v["name"]: v for v in pod["volumes"]}
    mounts = {m["name"]: m for m in guard["volumeMounts"]}
    assert mounts["seal-store"]["mountPath"] == os.path.dirname(env["GUARD_SEAL_STORE"])
    assert volumes["seal-store"]["persistentVolumeClaim"]["claimName"] == claim["metadata"]["name"]
    secret = volumes["seal-read-token"]["secret"]
    assert secret["secretName"] == "write-guard-seal-read-token" and secret["optional"] is True
    assert mounts["seal-read-token"]["readOnly"] is True
    assert "seal-store" not in {v["name"] for d in docs(APP / "deployment.yaml") if d["kind"] == "Deployment"
                                for v in d["spec"]["template"]["spec"]["volumes"]}


def test_only_the_sandbox_supervisors_of_the_workflow_agents_reach_the_read():
    (policy,) = docs(COMPONENT / "networkpolicy.yaml")
    assert "egress" not in policy["spec"]
    (rule,) = policy["spec"]["ingress"]
    (peer,) = rule["fromEndpoints"]
    assert peer["matchLabels"] == {
        "io.kubernetes.pod.namespace": "agents-workflows", "openshell.ai/boundary-role": "supervisor",
        "openshell.ai/managed-by": "openshell", "io.cilium.k8s.policy.cluster": "${CLUSTER_NAME}"}
    assert [p["port"] for t in rule["toPorts"] for p in t["ports"]] == ["8082"]
    (base,) = docs(APP / "networkpolicy.yaml")
    assert "8082" not in json.dumps(base)


# --- the commands of the docs, with sops and a key of this test only.

def owner_commands() -> str:
    text = (ROOT / "docs/apps/write-guard.md").read_text()
    part = text[text.index("#### The bearer of the read"):]
    return part.split("```bash\n", 1)[1].split("```", 1)[0]


@pytest.fixture
def workstation(tmp_path):
    """A repository with bin/sops and the rules of .sops.yaml, each recipient
    of them the throwaway key. It gives a run of the commands, and a decrypt."""
    if not os.environ.get("CI"):
        pytest.skip("sops and age are downloaded in CI only")
    tools, repo, home = tmp_path / "tools", tmp_path / "repo", tmp_path / "home"
    for folder in (tools, repo / "bin", home):
        folder.mkdir(parents=True)
    version = pinned("SOPS_VERSION")
    (tools / "sops").write_bytes(download(
        f"https://github.com/getsops/sops/releases/download/{version}/sops-{version}.linux.amd64",
        pinned("SOPS_SHA256")))
    version = pinned("AGE_VERSION")
    with tarfile.open(fileobj=io.BytesIO(download(
            f"https://github.com/FiloSottile/age/releases/download/{version}/age-{version}-linux-amd64.tar.gz",
            pinned("AGE_SHA256")))) as tar:
        (tools / "age-keygen").write_bytes(tar.extractfile("age/age-keygen").read())
    for tool in tools.iterdir():
        tool.chmod(0o755)
    key = home / "key.txt"
    subprocess.run([tools / "age-keygen", "-o", key], check=True, capture_output=True)
    recipient = subprocess.run([tools / "age-keygen", "-y", key], check=True, capture_output=True,
                               text=True).stdout.strip()
    rules = yaml.safe_load((ROOT / ".sops.yaml").read_text())
    for rule in rules["creation_rules"]:
        rule["age"] = recipient
        rule.pop("kms", None)
    (repo / ".sops.yaml").write_text(yaml.safe_dump(rules, sort_keys=False))
    shutil.copy(ROOT / "bin/sops", repo / "bin/sops")
    for path in READ_TOKEN_FILES:
        (repo / path).parent.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True)
    env = {"PATH": f"{tools}:/usr/bin:/bin", "HOME": str(home), "SOPS_AGE_KEY_FILE": str(key)}

    def run() -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "-c", owner_commands()], cwd=repo / "bin", env=env, check=False,
                              capture_output=True, text=True, timeout=60)

    def decrypt(path: str) -> dict:
        done = subprocess.run([tools / "sops", "decrypt", repo / path], env=env, check=True, capture_output=True,
                              text=True)
        return yaml.safe_load(done.stdout)

    return repo, tools, run, decrypt


READ_TOKEN_FILES = {
    "kubernetes/apps/ai/agents/infra/write-guard/seal-records/secret-seal-read-token.sops.yaml":
        ("write-guard-seal-read-token", "agents-infra"),
    "kubernetes/apps/ai/agents/workflows/run-receiver/app/secret-seal-read-token.sops.yaml":
        ("workflow-seal-read-token", "agents-workflows"),
}


def test_the_commands_of_the_docs_make_both_files_and_show_no_value(workstation):
    repo, _, run, decrypt = workstation
    seen = set()
    for _ in range(2):  # the second run makes a new value
        done = run()
        assert done.returncode == 0, "the commands failed"
        assert done.stdout == "ok: 2 files, one value, both encrypted\n"
        values = set()
        for path, (name, namespace) in READ_TOKEN_FILES.items():
            secret = decrypt(path)
            assert (secret["kind"], secret["metadata"]) == ("Secret", {"name": name, "namespace": namespace})
            assert set(secret["stringData"]) == {"SEAL_READ_TOKEN"}
            values.add(secret["stringData"]["SEAL_READ_TOKEN"])
        (value,) = values
        hidden = [done.stdout, done.stderr, *((repo / p).read_text() for p in READ_TOKEN_FILES)]
        assert len(value) == 64 and not any(value in text for text in hidden)
        seen.add(value)
    assert len(seen) == 2


def test_the_commands_of_the_docs_change_no_file_when_a_step_fails(workstation):
    repo, tools, run, _ = workstation
    # A sops that encrypts the first file and fails on the second one.
    (tools / "sops").rename(tools / "real-sops")
    (tools / "sops").write_text('#!/bin/sh\ncase "$*" in *run-receiver*) exit 1;; esac\n'
                                f'exec {tools}/real-sops "$@"\n')
    (tools / "sops").chmod(0o755)
    done = run()
    assert done.returncode != 0 and "ok:" not in done.stdout
    assert not any((repo / p).exists() for p in READ_TOKEN_FILES)
