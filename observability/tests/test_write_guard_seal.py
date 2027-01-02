"""The seal record of the write guard (effort 0012 of tnwks-coe, contract C8;
docs/apps/write-guard.md, "The seal record").

- off, the default: no endpoint, and a sealed file is written as before;
- on: the endpoint of the seal plugin (the bearer, the size, the closed
  schema, the target list of the default branch, the card), the store of the
  digests, and rule 9 on each write tool that makes a file;
- OQ-001: a sealed dummy file passes the guard, and OQ-015: a file of
  another domain with no card does not. The files hold made-up values. The
  test of OQ-001 with sops, a throwaway age key and the pinned scanner runs
  in CI only, as the scanner test of test_write_guard.py.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import re
import secrets
import socket
import subprocess
import sys
import tarfile
import threading
import urllib.request
import uuid

import pytest
import yaml
from test_write_guard import (  # noqa: F401
    APP,
    OWNER,
    ROOT,
    branch_write,
    call,
    docker,
    post,
    serve,
    verdict,
    world,
)

INFRA = ("kubernetes/apps/example/app/one.sops.yaml", "kubernetes/apps/example/app/two.sops.yaml")
HOUSE = "kubernetes/apps/house/app/house.sops.yaml"
CARDED = "kubernetes/apps/example/app/carded.sops.yaml"
NEW = "kubernetes/apps/example/new/new.sops.yaml"
LIST = "kubernetes/apps/ai/agents/infra/agent/config/seal-targets.yaml"
BEARER = "example-" + "b" * 40
# The reasons of contract C8, as the plugin knows them (HANDOFF.md of the seal
# plugin in tnwks-agent-image).
REASONS = {"bad-request", "request-id-reused", "unknown-target", "path-not-a-copy", "copies-incomplete",
           "path-not-on-main", "path-on-main", "approval-missing", "unavailable"}


def entry(name: str, *paths: str, domain: str = "infra", card: bool = False) -> dict:
    return {"name": name, "domain": domain, "kind": "made", "length": 48, "alphabet": "abcdef0123456789",
            "copies": [{"path": p, "secret": "example", "namespace": "example", "key": "value"} for p in paths],
            "recipients": {"age": ["age1example"], "kms": []}, "card": card}


TARGETS = [entry("example-target", *INFRA), entry("house-target", HOUSE, domain="house"),
           entry("carded-target", CARDED, card=True), entry("new-target", NEW)]


def dummy() -> str:
    """A text of the form of a sealed file, with random bytes."""
    data, iv, tag = (base64.b64encode(secrets.token_bytes(n)).decode() for n in (32, 32, 16))
    enc = f"ENC[AES256_GCM,data:{data},iv:{iv},tag:{tag},type:str]"
    return f"apiVersion: v1\nkind: Secret\nmetadata:\n    name: example\ndata:\n    value: {enc}\n"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def record(texts: dict[str, str], target: str = "example-target", action: str = "rotate", card: str | None = None,
           **change) -> dict:
    return {"version": 1, "request_id": str(uuid.uuid4()), "action": action, "target": target, "card_id": card,
            "files": [{"path": p, "sha256": sha(t)} for p, t in texts.items()], **change}


@pytest.fixture
def sealing(world, tmp_path, monkeypatch):  # noqa: F811
    g, _, gh = world
    token = tmp_path / "seal-token"
    token.write_text(BEARER + "\n")
    monkeypatch.setattr(g, "SEAL", "on")
    monkeypatch.setattr(g, "SEAL_TOKEN_FILE", str(token))
    gh.blobs = {}
    gh.branch_files = {}

    def put(path: str, text: str | None) -> None:
        folder, _, name = path.rpartition("/")
        listing = [e for e in gh.folders.get(folder, []) if e["name"] != name]
        if text is not None:
            blob = hashlib.sha1(text.encode()).hexdigest()
            gh.blobs[blob] = text
            listing.append({"name": name, "type": "file", "sha": blob})
        gh.folders[folder] = listing

    def get(path: str):
        m = re.fullmatch(r"/repos/[^/]+/tnwks-ops/git/blobs/([0-9a-f]{40})", path)
        if m:
            gh.fails("blob")
            return {"encoding": "base64", "content": base64.encodebytes(gh.blobs[m[1]].encode()).decode()}
        m = re.fullmatch(r"/repos/[^/]+/[^/]+/contents/([^?]*)\?ref=feat/?.*x", path)
        if m:
            text = gh.branch_files[m[1]]
            return {"type": "file", "encoding": "base64", "sha": "e" * 40,
                    "content": base64.b64encode(text.encode()).decode()}
        return gh.get(path)

    monkeypatch.setattr(g, "get", get)
    gh.put = put
    put(LIST, yaml.safe_dump({"targets": TARGETS}, sort_keys=False))
    for path in (*INFRA, HOUSE, CARDED):
        put(path, "old\n")
    guard = g.Guard()
    guard.resolve()
    return g, guard, gh


def reason(sealing, body: dict | bytes) -> str:
    g, guard, _ = sealing
    try:
        guard.seal(body if isinstance(body, bytes) else json.dumps(body).encode())
    except g.SealRefused as e:
        assert e.reason in REASONS and e.status == (409 if e.reason == "request-id-reused" else 403)
        return e.detail
    return "accepted"


def push(files: dict[str, str], repo: str = "tnwks-ops") -> bytes:
    return call("push_files", owner=OWNER, repo=repo, branch="feat/x", message="chore: a sealed file",
                files=[{"path": p, "content": t} for p, t in files.items()])


def one(path: str, text: str, **extra) -> bytes:
    return branch_write(path=path, content=text, **extra)


def edit(path: str, old: str, new: str) -> bytes:
    return call("edit_file", owner=OWNER, repo="tnwks-ops", branch="feat/x", path=path, sha="e" * 40,
                message="chore: an edit", edits=[{"old_text": old, "new_text": new}])


# --- Off: the behaviour of before.

def test_the_seal_record_is_off_by_default(world):  # noqa: F811
    g, guard, gh = world
    assert g.SEAL == "off" and guard.seal_on is False and guard.seal_ids is None
    assert verdict(world, "write", one(INFRA[0], dummy())) == "admitted"
    assert verdict(world, "write", push({p: dummy() for p in INFRA})) == "admitted"
    assert not [c for c in gh.calls if "contents" in c or "blobs" in c]
    server = serve(world)
    try:
        assert post(server, "/seal", json.dumps(record({INFRA[0]: "x"})).encode(),
                    {"Authorization": f"Bearer {BEARER}", "Content-Type": "application/json"}) == 403
    finally:
        server.shutdown()


def test_the_deployment_turns_it_on_and_starts_with_no_token():
    docs = [d for d in yaml.safe_load_all((APP / "deployment.yaml").read_text()) if d]
    spec = next(d for d in docs if d["kind"] == "Deployment")["spec"]["template"]["spec"]
    (c,) = spec["containers"]
    assert {e["name"]: e.get("value") for e in c["env"]}["GUARD_SEAL"] == "on"
    (volume,) = [v for v in spec["volumes"] if v["name"] == "seal-token"]
    assert volume["secret"]["secretName"] == "write-guard-seal-token" and volume["secret"]["optional"] is True
    assert [p["containerPort"] for p in c["ports"]] == [8080, 8081]


@pytest.mark.parametrize("value", ["", "On", "true", "1"])
def test_another_value_of_the_switch_does_not_start(world, monkeypatch, value):  # noqa: F811
    g, _, _ = world
    monkeypatch.setattr(g, "SEAL", value)
    with pytest.raises(ValueError):
        g.Guard()


@pytest.mark.parametrize("switch", ["on", "off"])
def test_the_process_opens_the_second_port_only_when_on(tmp_path, switch):
    ports = []
    for _ in range(2):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
    for name, text in (("terms", "zorblax"), ("ask", ""), ("gate", ""), ("expected", ""), ("token", BEARER)):
        (tmp_path / name).write_text(text + "\n")
    env = {"GUARD_SEAL": switch, "PORT": str(ports[0]), "GUARD_SEAL_PORT": str(ports[1]),
           "GITHUB_API": "http://127.0.0.1:1", "GUARD_SEAL_TOKEN_FILE": str(tmp_path / "token"),
           "PYTHONUNBUFFERED": "1", **{f"GUARD_{n.upper()}_FILE": str(tmp_path / n)
                                       for n in ("terms", "ask", "gate", "expected")}}
    process = subprocess.Popen([sys.executable, "-I", str(APP / "guard.py")], env=env, stdout=subprocess.PIPE,
                               text=True)
    try:
        for line in process.stdout:
            if f"listening={ports[0]} " in line:
                break
        with socket.socket() as s:
            assert (s.connect_ex(("127.0.0.1", ports[1])) == 0) is (switch == "on")
    finally:
        process.kill()
        process.wait()


# --- The endpoint.

def ask(server, body: bytes, **headers) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=30)
    sent = {"Authorization": f"Bearer {BEARER}", "Content-Type": "application/json",
            **{k.replace("_", "-"): v for k, v in headers.items()}}
    cut = False
    try:
        try:
            conn.request("POST", headers.get("path", "/seal"), body=body,
                         headers={k: v for k, v in sent.items() if v is not None and k != "path"})
        except (BrokenPipeError, ConnectionResetError):
            # The guard refuses a bad request before it reads the body, and
            # closes. The answer is there to read: with none, the next line fails.
            cut = True
        answer = conn.getresponse()
        assert not (cut and answer.status == 200), "accepted before the whole body was sent"
        return answer.status, json.loads(answer.read())
    finally:
        conn.close()


@pytest.fixture
def endpoint(sealing):
    g, guard, _ = sealing
    server = g.http.server.ThreadingHTTPServer(("127.0.0.1", 0), g.seal_handler(guard))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def test_the_endpoint_answers_as_the_contract_says(endpoint, capsys):
    body = record({p: dummy() for p in INFRA})
    want = (200, {"request_id": body["request_id"], "result": "accepted"})
    assert ask(endpoint, json.dumps(body).encode()) == want
    assert ask(endpoint, json.dumps(body).encode()) == want
    other = {**body, "action": "seal"}
    assert ask(endpoint, json.dumps(other).encode()) == (
        409, {"request_id": body["request_id"], "result": "refused", "reason": "request-id-reused"})
    out = capsys.readouterr().out
    assert f"request={body['request_id']} action=rotate target=example-target card=none files={INFRA[0]}:" in out
    assert BEARER not in out and "Bearer" not in out


@pytest.mark.parametrize("value", [None, "", "Bearer", "Bearer x", BEARER, f"bearer {BEARER}", f"Bearer {BEARER}x",
                                   f"Bearer {BEARER[:-1]}", f"Basic {BEARER}"])
def test_another_bearer_is_refused(endpoint, capsys, value):
    body = json.dumps(record({p: dummy() for p in INFRA})).encode()
    assert ask(endpoint, body, Authorization=value) == (
        401, {"request_id": None, "result": "refused", "reason": "bearer"})
    assert BEARER not in capsys.readouterr().out


def test_the_bearer_is_compared_in_constant_time(sealing, monkeypatch):
    g, _, _ = sealing
    seen = []
    real = g.hmac.compare_digest
    monkeypatch.setattr(g.hmac, "compare_digest", lambda a, b: seen.append((len(a), len(b))) or real(a, b))
    g.seal_bearer([f"Bearer {BEARER}"])
    with pytest.raises(g.SealRefused):
        g.seal_bearer(["short"])
    assert seen == [(32, 32), (32, 32)]


@pytest.mark.parametrize("content", [None, "", "pending", "x" * 31])
def test_no_whole_token_file_refuses_each_seal_and_no_other_write(sealing, endpoint, tmp_path, monkeypatch, content):
    g, _, _ = sealing
    path = tmp_path / "other-token"
    if content is not None:
        path.write_text(content)
    monkeypatch.setattr(g, "SEAL_TOKEN_FILE", str(path))
    status, answer = ask(endpoint, b"{}", Authorization=f"Bearer {content or ''}")
    assert (status, answer["reason"]) == (403, "unavailable")
    assert verdict(sealing, "write", branch_write()) == "admitted"


def test_the_form_of_the_request_is_checked(endpoint):
    good = json.dumps(record({p: dummy() for p in INFRA})).encode()
    refused = (403, {"request_id": None, "result": "refused", "reason": "bad-request"})
    assert ask(endpoint, good, path="/write")[0] == 404
    assert ask(endpoint, good, Content_Type="text/plain")== refused
    assert ask(endpoint, b" " * (64 * 1024 + 1))== refused
    assert ask(endpoint, iter([good]))== refused
    assert ask(endpoint, good)[0] == 200


FILES = {p: "x" for p in INFRA}


def test_a_refusal_has_the_request_id_and_a_reason_of_the_contract(sealing, endpoint, capsys):
    _, _, gh = sealing
    house = record({HOUSE: "x"}, "house-target")
    short = record({INFRA[0]: "x"})
    extra = record(FILES, extra="zorblax")
    for body, want in ((house, "approval-missing"), (short, "copies-incomplete"), (extra, "bad-request")):
        assert ask(endpoint, json.dumps(body).encode()) == (
            403, {"request_id": body["request_id"], "result": "refused", "reason": want})
    gh.failing.add("ref")
    down = record(FILES)
    assert ask(endpoint, json.dumps(down).encode()) == (
        403, {"request_id": down["request_id"], "result": "refused", "reason": "unavailable"})
    out = capsys.readouterr().out
    assert f"status=403 reason=unavailable detail=github request={down['request_id']}" in out
    assert "zorblax" not in out


@pytest.mark.parametrize("change", [
    {"version": 2}, {"version": True}, {"version": "1"}, {"extra": 1}, {"request_id": "x"}, {"request_id": None},
    {"request_id": str(uuid.uuid4()).upper().replace("0", "A")}, {"action": "card"}, {"action": None},
    {"action": ["seal"]}, {"target": "Example"}, {"target": "../x"}, {"target": None}, {"card_id": ""},
    {"card_id": "yes"}, {"card_id": 1}, {"files": []}, {"files": {}}, {"files": ["x"]},
    {"files": [{"path": INFRA[0], "sha256": "A" * 64}]}, {"files": [{"path": INFRA[0]}]},
    {"files": [{"path": INFRA[0], "sha256": "a" * 64, "value": "x"}]},
    {"files": [{"path": "/" + INFRA[0], "sha256": "a" * 64}]}, {"files": [{"path": "a/../b", "sha256": "a" * 64}]},
    {"files": [{"path": "a\nb", "sha256": "a" * 64}]}, {"files": [{"path": INFRA[0], "sha256": "a" * 64}] * 2},
    {"files": [{"path": f"a/{n}", "sha256": "a" * 64} for n in range(21)]}])
def test_a_body_off_the_closed_schema_is_refused(sealing, change):
    assert reason(sealing, record(FILES, **change)) in ("schema", "version")


@pytest.mark.parametrize("field", ["version", "request_id", "action", "target", "card_id", "files"])
def test_a_missing_or_a_twice_field_is_refused(sealing, field):
    body = record(FILES)
    twice = json.dumps(body)[:-1] + f', "{field}": {json.dumps(body[field])}}}'
    assert reason(sealing, twice.encode()) == "json"
    body = record(FILES)
    del body[field]
    assert reason(sealing, body) == "schema"


@pytest.mark.parametrize("body", [b"", b"[]", b"null", b"\xff", b"{", b"[" * 60000])
def test_a_body_that_is_no_object_is_refused(sealing, body):
    assert reason(sealing, body) in ("json", "schema")


def refused_calls() -> dict[str, dict]:
    """A call for each reason of the contract; request-id-reused and
    unavailable need a step before the call, in the test."""
    card = str(uuid.uuid4())
    return {"bad-request": record(FILES, version=2), "request-id-reused": record(FILES),
            "unknown-target": record(FILES, "no-target"), "path-not-a-copy": record({**FILES, HOUSE: "x"}),
            "copies-incomplete": record({INFRA[0]: "x"}), "path-not-on-main": record({NEW: "x"}, "new-target"),
            "path-on-main": record(FILES, action="create", card=card),
            "approval-missing": record({HOUSE: "x"}, "house-target"), "unavailable": record(FILES)}


def test_there_is_a_call_for_each_reason_of_the_contract():
    assert set(refused_calls()) == REASONS


@pytest.mark.parametrize("want", sorted(REASONS))
def test_each_reason_of_the_contract(sealing, endpoint, want):
    _, guard, gh = sealing
    body = refused_calls()[want]
    raw = json.dumps(body).encode()
    if want == "request-id-reused":
        assert ask(endpoint, json.dumps({**body, "action": "seal"}).encode())[0] == 200
    if want == "unavailable":
        gh.failing.add("ref")
    before = dict(guard.seals.records)
    answer = (409 if want == "request-id-reused" else 403,
              {"request_id": body["request_id"], "result": "refused", "reason": want})
    assert ask(endpoint, raw) == answer
    assert guard.seals.records == before
    # The same body gets the same answer, also when main can be read again.
    gh.failing.clear()
    assert ask(endpoint, raw) == answer
    # And another body under the same request ID is refused.
    assert ask(endpoint, raw + b" ") == (409, {**answer[1], "reason": "request-id-reused"})


def test_refusals_do_not_push_a_seal_out(sealing, monkeypatch):
    g, guard, _ = sealing
    monkeypatch.setattr(g, "SEAL_MAX_RECORDS", 2)
    assert reason(sealing, record(FILES)) == "accepted"
    for _ in range(4):
        assert reason(sealing, record({INFRA[0]: "x"})) == "copies-incomplete"
    assert len(guard.seals.records) == 1 and len(guard.seals.refusals) == 2


# --- The agreed semantics of C8.

def test_a_seal_of_all_copies_of_an_infra_target_needs_no_card(sealing):
    for action in ("seal", "rotate"):
        assert reason(sealing, record(FILES, action=action)) == "accepted"


def test_the_files_are_exactly_the_copies_of_the_target_on_main(sealing):
    assert reason(sealing, record({INFRA[0]: "x"})) == "copies-incomplete"
    assert reason(sealing, record({**FILES, HOUSE: "x"})) == "path-not-a-copy"
    assert reason(sealing, record({INFRA[0]: "x", "kubernetes/other.sops.yaml": "x"})) == "path-not-a-copy"
    assert reason(sealing, record(FILES, target="no-target")) == "unknown-target"


def test_seal_and_rotate_need_the_files_and_create_needs_none(sealing):
    _, _, gh = sealing
    card = str(uuid.uuid4())
    for action in ("seal", "rotate"):
        assert reason(sealing, record({NEW: "x"}, "new-target", action)) == "path-not-on-main"
    assert reason(sealing, record({NEW: "x"}, "new-target", "create", card)) == "accepted"
    assert reason(sealing, record(FILES, action="create", card=card)) == "path-on-main"
    # One copy there and one not: neither action takes it.
    gh.put(INFRA[1], None)
    assert reason(sealing, record(FILES)) == "path-not-on-main"
    assert reason(sealing, record(FILES, action="create", card=card)) == "path-on-main"


@pytest.mark.parametrize("target, path, action", [
    ("house-target", HOUSE, "seal"), ("house-target", HOUSE, "rotate"), ("carded-target", CARDED, "rotate"),
    ("carded-target", CARDED, "seal"), ("new-target", NEW, "create")])
def test_a_card_is_needed_for_another_domain_a_card_target_and_create(sealing, target, path, action):
    assert reason(sealing, record({path: "x"}, target, action)) == "approval-missing"
    assert reason(sealing, record({path: "x"}, target, action, str(uuid.uuid4()))) == "accepted"


@pytest.mark.parametrize("kind", ["ref", "contents", "blob"])
def test_a_read_of_main_that_fails_refuses(sealing, kind):
    _, _, gh = sealing
    gh.failing.add(kind)
    assert reason(sealing, record(FILES)) == "github"


@pytest.mark.parametrize("text", [None, "", "targets: x\n", "other: []\n", "targets:\n  - name: example-target\n",
                                  "targets: &a\n  - *a\n"])
def test_no_whole_target_list_refuses(sealing, text):
    _, _, gh = sealing
    gh.put(LIST, text)
    assert reason(sealing, record(FILES)) == "target-list"


def test_a_slow_check_stores_nothing(sealing, monkeypatch):
    g, guard, _ = sealing
    monkeypatch.setattr(g, "SEAL_DEADLINE", -1)
    assert reason(sealing, record(FILES)) == "deadline"
    assert guard.seals.records == {}


# --- The store.

def test_the_store_drops_a_record_after_seven_days(sealing, monkeypatch):
    g, _, _ = sealing
    text = dummy()
    assert g.SEAL_KEEP_SECONDS == 7 * 24 * 3600
    assert reason(sealing, record({p: text for p in INFRA})) == "accepted"
    now = g.time.time()
    monkeypatch.setattr(g.time, "time", lambda: now + 7 * 24 * 3600 - 60)
    assert verdict(sealing, "write", one(INFRA[0], text)) == "admitted"
    monkeypatch.setattr(g.time, "time", lambda: now + 7 * 24 * 3600 + 1)
    assert verdict(sealing, "write", one(INFRA[0], text)) == "seal-digest"


def test_a_restart_with_no_store_drops_each_record(sealing):
    g, _, gh = sealing
    text = dummy()
    assert reason(sealing, record({p: text for p in INFRA})) == "accepted"
    again = g.Guard()
    again.resolve()
    assert verdict((g, again, gh), "write", one(INFRA[0], text)) == "seal-digest"


def test_the_store_has_a_limit_and_drops_the_oldest(sealing, monkeypatch):
    g, guard, _ = sealing
    monkeypatch.setattr(g, "SEAL_MAX_RECORDS", 2)
    bodies = [record(FILES) for _ in range(3)]
    assert [reason(sealing, b) for b in bodies] == ["accepted"] * 3
    assert list(guard.seals.records) == [b["request_id"] for b in bodies[1:]]


# --- Rule 9: each write tool that makes a file.

def test_each_file_tool_needs_the_digest(sealing):
    _, _, gh = sealing
    texts = {p: dummy() for p in INFRA}
    gh.branch_files[INFRA[0]] = texts[INFRA[0]].replace("name: example", "name: before")
    writes = {"create_or_update_file": ("write", one(INFRA[0], texts[INFRA[0]])),
              "push_files": ("write", push({**texts, "kubernetes/apps/example/app/kustomization.yaml": "a: 1\n"})),
              "edit_file": ("edit", edit(INFRA[0], "name: before", "name: example"))}
    assert {k: verdict(sealing, *w) for k, w in writes.items()} == dict.fromkeys(writes, "seal-digest")
    assert reason(sealing, record(texts)) == "accepted"
    assert {k: verdict(sealing, *w) for k, w in writes.items()} == dict.fromkeys(writes, "admitted")


def test_a_changed_byte_or_another_path_is_refused(sealing):
    texts = {p: dummy() for p in INFRA}
    assert reason(sealing, record(texts)) == "accepted"
    assert verdict(sealing, "write", one(INFRA[0], texts[INFRA[0]] + "\n")) == "seal-digest"
    assert verdict(sealing, "write", one(INFRA[0], texts[INFRA[1]])) == "seal-digest"
    assert verdict(sealing, "write", one(HOUSE, texts[INFRA[0]])) == "seal-digest"
    assert verdict(sealing, "write", push({**texts, HOUSE: "x"})) == "seal-digest"


def test_the_files_of_one_call_are_of_one_request_id(sealing):
    first, second = ({p: dummy() for p in INFRA} for _ in range(2))
    assert reason(sealing, record(first)) == reason(sealing, record(second)) == "accepted"
    assert verdict(sealing, "write", push(first)) == verdict(sealing, "write", push(second)) == "admitted"
    assert verdict(sealing, "write", push({INFRA[0]: first[INFRA[0]], INFRA[1]: second[INFRA[1]]})) == "seal-digest"


@pytest.mark.parametrize("path", ["a.SOPS.yaml", "a%2Esops%2Eyaml", "a%252esops%252eyaml", "x.sops.d/plain.yaml",
                                  "/a.sops.yaml", "a.sops.yaml/", "dir/.sops.yaml", "./.sops.yaml", ".sops.yml"])
def test_another_form_of_a_sealed_path_is_sealed_too(sealing, path):
    assert verdict(sealing, "write", one(path, "x")) == "seal-digest"


@pytest.mark.parametrize("path", [".sops.yaml", "docs/operations/sops.md", "a.yaml", "bin/sops", "100%.txt"])
def test_a_file_that_is_not_sealed_needs_no_digest(sealing, path):
    assert verdict(sealing, "write", one(path, "x")) == "admitted"


def test_a_file_entry_with_no_path_or_text_is_refused(sealing):
    for files in (None, "x", ["x"], [{"content": "x"}], [{"path": INFRA[0]}], [{"path": INFRA[0], "content": 1}]):
        body = call("push_files", owner=OWNER, repo="tnwks-ops", branch="feat/x", message="m", files=files)
        assert verdict(sealing, "write", body) == "seal-digest"


def test_the_rule_holds_in_the_repository_of_the_list_only(sealing):
    _, guard, _ = sealing
    assert verdict(sealing, "write", one(INFRA[0], "x", repo="tnwks-coe")) == "admitted"
    guard.seal_ids = None
    assert verdict(sealing, "write", one(INFRA[0], "x")) == "seal-unresolved"
    assert verdict(sealing, "write", branch_write()) == "admitted"


def test_the_other_rules_still_hold_for_a_sealed_file(sealing):
    texts = {INFRA[0]: "PLANTED_KEY_FORM", INFRA[1]: "zorblax"}
    assert reason(sealing, record(texts)) == "accepted"
    assert verdict(sealing, "write", one(INFRA[0], texts[INFRA[0]])) == "secret"
    assert verdict(sealing, "write", one(INFRA[1], texts[INFRA[1]])) == "privacy"
    assert verdict(sealing, "write", one(INFRA[0], texts[INFRA[0]], branch="main")) in ("secret", "default-branch")


# --- OQ-015: a sealed file of another domain with no card.

def test_oq_015_a_file_of_another_domain_with_no_card_is_refused(sealing):
    text = dummy()
    # The seal with no card, then the push of its file.
    assert reason(sealing, record({HOUSE: text}, "house-target")) == "approval-missing"
    assert verdict(sealing, "write", one(HOUSE, text)) == "seal-digest"
    # The file of an infra seal, on the path of the other domain; and the
    # path of the other domain under the name of an infra target.
    assert reason(sealing, record({p: text for p in INFRA})) == "accepted"
    assert verdict(sealing, "write", one(HOUSE, text)) == "seal-digest"
    assert reason(sealing, record({HOUSE: text})) == "path-not-a-copy"
    # With the card, the same file passes.
    assert reason(sealing, record({HOUSE: text}, "house-target", card=str(uuid.uuid4()))) == "accepted"
    assert verdict(sealing, "write", one(HOUSE, text)) == "admitted"


# --- OQ-001: a sealed dummy file passes the guard, with the pinned scanner.

def pinned(name: str) -> str:
    """A pin of the workflow that installs sops and age."""
    text = (ROOT / ".github/workflows/ansible-hosts.yaml").read_text()
    (value,) = re.findall(rf"^ +{name}: \"?([^\s\"]+)\"?$", text, re.MULTILINE)
    return value


def download(url: str, digest: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as answer:
        data = answer.read()
    assert hashlib.sha256(data).hexdigest() == digest
    return data


def test_oq_001_a_sealed_dummy_file_passes_the_pinned_scanner(sealing, tmp_path, monkeypatch):
    tool = docker()
    g, guard, _ = sealing
    sops, keygen = tmp_path / "sops", tmp_path / "age-keygen"
    version = pinned("SOPS_VERSION")
    sops.write_bytes(download(f"https://github.com/getsops/sops/releases/download/{version}/"
                              f"sops-{version}.linux.amd64", pinned("SOPS_SHA256")))
    version = pinned("AGE_VERSION")
    with tarfile.open(fileobj=io.BytesIO(download(
            f"https://github.com/FiloSottile/age/releases/download/{version}/age-{version}-linux-amd64.tar.gz",
            pinned("AGE_SHA256")))) as tar:
        keygen.write_bytes(tar.extractfile("age/age-keygen").read())
    for path in (sops, keygen):
        path.chmod(0o755)
    # A key of this test only. Its file goes with the folder of the test.
    key = tmp_path / "key.txt"
    subprocess.run([keygen, "-o", key], check=True, capture_output=True)
    recipient = subprocess.run([keygen, "-y", key], check=True, capture_output=True, text=True).stdout.strip()

    def sealed() -> str:
        value = base64.b64encode(secrets.token_hex(24).encode()).decode()
        plain = yaml.safe_dump({"apiVersion": "v1", "kind": "Secret", "metadata": {
            "name": "example", "namespace": "example"}, "type": "Opaque", "data": {"value": value}})
        out = subprocess.run([sops, "--encrypt", "--age", recipient, "--encrypted-regex", "^(data|stringData)$",
                              "--input-type", "yaml", "--output-type", "yaml", "/dev/stdin"], input=plain,
                             check=True, capture_output=True, text=True, cwd=tmp_path).stdout
        assert value not in out and "ENC[AES256_GCM," in out
        back = subprocess.run([sops, "--decrypt", "--input-type", "yaml", "--output-type", "yaml", "/dev/stdin"],
                              input=out, check=True, capture_output=True, text=True, cwd=tmp_path,
                              env={"SOPS_AGE_KEY_FILE": str(key), "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
        assert yaml.safe_load(back.stdout)["data"]["value"] == value
        return out

    # The scanner of the guard: its pinned image, its flags and its config.
    docs = [d for d in yaml.safe_load_all((APP / "deployment.yaml").read_text()) if d]
    (init,) = next(d for d in docs if d["kind"] == "Deployment")["spec"]["template"]["spec"]["initContainers"]
    # As the init container does, the binary is copied out of the image: a
    # container for each scan can take longer than the guard waits.
    scanner = tmp_path / "betterleaks"
    subprocess.run([tool, "pull", "-q", init["image"]], check=True, capture_output=True)
    box = subprocess.run([tool, "create", init["image"]], check=True, capture_output=True, text=True).stdout.strip()
    try:
        subprocess.run([tool, "cp", f"{box}:{init['command'][1]}", str(scanner)], check=True, capture_output=True)
    finally:
        subprocess.run([tool, "rm", "-f", box], check=False, capture_output=True)
    scanner.chmod(0o755)
    monkeypatch.setattr(g, "BETTERLEAKS", str(scanner))
    monkeypatch.setattr(g, "BETTERLEAKS_CONFIG", str(APP / "betterleaks.toml"))
    planted = "ghp_" + "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789")
                               for _ in range(36))
    # The scanner runs, and finds a key form: a pass below is a real pass.
    ran = subprocess.run([scanner, *g.SCANNER_FLAGS, "--config", g.BETTERLEAKS_CONFIG], input=f"x = '{planted}'",
                         capture_output=True, text=True, check=False, cwd="/tmp")
    assert ran.returncode == 1, f"the scanner gives {ran.returncode}: {ran.stderr[-500:]}"
    assert verdict(sealing, "write", one("a.txt", f"x = '{planted}'")) == "secret"

    texts = {p: sealed() for p in INFRA}
    assert verdict(sealing, "write", push(texts)) == "seal-digest"
    assert reason(sealing, record(texts)) == "accepted"
    assert verdict(sealing, "write", push(texts)) == "admitted"
    assert verdict(sealing, "write", one(INFRA[0], texts[INFRA[0]])) == "admitted"
    # More files, each with its own random bytes, and the form of a KMS entry.
    for _ in range(20):
        text = sealed()
        wrapped = base64.b64encode(secrets.token_bytes(184)).decode()
        kms = ("sops:\n    kms:\n        - arn: arn:aws:kms:us-east-1:000000000000:key/" + str(uuid.uuid4())
               + f"\n          created_at: \"2026-01-01T00:00:00Z\"\n          enc: {wrapped}\n"
               "          aws_profile: \"\"\n")
        assert text.count("\nsops:\n") == 1
        guard.scan([("content", text)])
        guard.scan([("content", text.replace("\nsops:\n", "\n" + kms))])


# --- The reader of the target list, against PyYAML.

README = """\
# The target list.
targets:
  - name: example-target
    domain: infra
    kind: made            # or typed, with no length and no alphabet
    length: 48
    alphabet: abcdefghijklmnopqrstuvwxyz0123456789
    copies:
      - path: kubernetes/apps/example/app/example.sops.yaml
        secret: example   # the name of the Kubernetes Secret
        namespace: example
        key: value        # the data key
    recipients:
      age: [age1abc, "age1def"]   # two
      kms: []             # the ARN of each KMS key
    card: false
"""


@pytest.mark.parametrize("text", [
    README, "---\n" + README, README.replace("\n", "\r\n"), README.replace("  - name", "- name").replace("\n    ", "\n  "),
    yaml.safe_dump({"targets": TARGETS}), yaml.safe_dump({"targets": TARGETS}, sort_keys=False, indent=4),
    README.replace("[]  ", "[arn:aws:kms:us-east-1:000000000000:key/x+arn:aws:iam::000000000000:role/x]"),
    README.replace("abcdefghijklmnopqrstuvwxyz0123456789", "'0123 #:[]{}\"'  # a comment"),
    "a: ['x, y', \"z\", w v]\nb: x#y\nc: it's\n"])
def test_the_reader_gives_what_pyyaml_gives(world, text):  # noqa: F811
    assert world[0].read_yaml(text) == yaml.safe_load(text)


@pytest.mark.parametrize("text", [
    "a: &x 1", "a: *x", "a: !!str 1", "a: |\n  x", "a: >\n  x", "a: {b: 1}", "a: \"x\\n\"", "a:\t1", "a: 1\na: 2",
    "a: yes", "a: Off", "a: 0123", "a: 1_000", "a: 0x1f", "a: 1.5", "a: ~", "a:", "a: [1", "a: [1]]", "a: [[1]]",
    "a: [1,]", "a: 'x' y", "a: 'it''s'", "a: x\n  y", "a: 1\n---\nb: 2", "a:\n    b: 1\n  c: 2", "- - 1", "a: b: c",
    "<<: 1", "a: 2026-01-01", "a: ? x", "", "# x", "a: x\n b: y", "a: \u2028x", "a: 1e3", "a: 12:30"])
def test_the_reader_refuses_the_rest_of_yaml(world, text):  # noqa: F811
    with pytest.raises(ValueError):
        world[0].read_yaml(text)


@pytest.mark.parametrize("change", [
    {"card": "false"}, {"card": None}, {"domain": "Infra"}, {"domain": None}, {"name": "carded-target"},
    {"copies": []}, {"copies": [{"path": "kubernetes/plain.yaml"}]}, {"copies": [{"path": INFRA[0]}] * 2},
    {"copies": [{"path": "../a.sops.yaml"}]}, {"copies": [{}]}])
def test_an_entry_that_is_not_whole_refuses_the_list(world, change):  # noqa: F811
    text = yaml.safe_dump({"targets": [{**TARGETS[0], **change}, *TARGETS[1:]]}).replace("null", "''")
    with pytest.raises(ValueError):
        world[0].read_targets(text)


def test_the_guard_reads_the_target_list_of_the_repository(world):  # noqa: F811
    """The list is not there until the image of the plugin is (effort 0012)."""
    path = ROOT / LIST
    assert world[0].SEAL_TARGETS == LIST
    if path.exists():
        text = path.read_text()
        assert world[0].read_yaml(text) == yaml.safe_load(text)
        world[0].read_targets(text)
