"""The edit server of infra and the /edit path of the write guard
(docs/apps/github-edit.md, docs/apps/write-guard.md).

edit_file changes part of a file: the agent names the blob SHA it read and,
for each change, the exact old text and the new text. The guard and the edit
server each read the file by that SHA and apply the same edits with the same
function, so the guard scans the whole file that the server writes. Here,
on a fake GitHub and a fake scanner, in this process and on loopback:

- the two copies of apply_edits (and EditError) are the same, letter for
  letter, and the function applies each edit once, to the file as read;
- the guard admits a clean edit, and refuses a term or a key form anywhere
  in the file that results (a term that the edit makes out of old and new
  text, and one that was there before), a file that is not that blob, the
  default branch, a name in another case, another
  tool on the route, and edit_file on the other routes; an ask-list
  repository takes an edit like any other;
- the server writes with the blob SHA as the base, with the token of the
  proxy only, refuses a call with no token, and logs no path or text;
- the pod: the edit server mounts no Secret and listens on the loopback,
  and the proxy sets the token on /edit as on /mcp.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import http.client
import importlib.util
import json
import re
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "kubernetes/apps/ai/agents/infra/write-guard/app/guard.py"
MCP_APP = ROOT / "kubernetes/apps/ai/agents/infra/github-mcp/app"
SERVER = MCP_APP / "edit/server.py"

# Made-up terms and names: none is a real term of the denylist.
TERMS = ["zorblax", "quill@example.invalid"]
OWNER = "iT3E"
BRANCH = "feat/x"
PATH = "docs/a.md"
FILE = "# A\n\nline one\nline two\nline three\n"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def blob(text: str) -> str:
    data = text.encode()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class FakeGitHub:
    """The repositories, files and writes of GitHub that the guard and the
    server read, by path."""

    def __init__(self):
        self.repos = {"tnwks-ops": (1, "main"), "tnwks-agent-image": (2, "main")}
        self.files = {("tnwks-ops", BRANCH, PATH): FILE, ("tnwks-ops", "main", PATH): FILE}
        self.puts: list[dict] = []
        self.tokens: list[str] = []
        self.conflict = False

    def answer(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        m = re.fullmatch(r"/repos/([^/]+)/([^/?]+)", path)
        if m and method == "GET":
            owner, name = urllib.parse.unquote(m[1]), urllib.parse.unquote(m[2]).lower()
            if owner.lower() != OWNER.lower() or name not in self.repos:
                return 404, {}
            rid, default = self.repos[name]
            return 200, {"id": rid, "full_name": f"{OWNER}/{name}", "default_branch": default}
        m = re.fullmatch(r"/repos/[^/]+/([^/]+)/contents/([^?]+)(?:\?ref=(.+))?", path)
        if m:
            repo, file = m[1], urllib.parse.unquote(m[2])
            if method == "GET":
                text = self.files.get((repo, urllib.parse.unquote(m[3] or ""), file))
                if text is None:
                    return 404, {}
                return 200, {"type": "file", "encoding": "base64", "sha": blob(text),
                             "content": base64.encodebytes(text.encode()).decode()}
            if method == "PUT":
                key = (repo, body["branch"], file)
                if self.conflict or key not in self.files or blob(self.files[key]) != body["sha"]:
                    return 409, {"message": "conflict"}
                text = base64.b64decode(body["content"]).decode()
                self.files[key] = text
                self.puts.append({**body, "text": text})
                return 200, {"commit": {"sha": "c" * 40}, "content": {"sha": blob(text)}}
        raise AssertionError((method, path))


# --- The function that both copies share.

def shared(path: Path) -> dict[str, str]:
    src = path.read_text()
    tree = ast.parse(src)
    return {n.name: ast.get_source_segment(src, n) for n in tree.body if getattr(n, "name", None) in
            ("EditError", "apply_edits")}


def test_the_guard_and_the_server_have_the_same_apply_edits():
    guard, server = shared(GUARD), shared(SERVER)
    assert set(server) == {"EditError", "apply_edits"}
    assert guard == server


@pytest.fixture
def server():
    return load("github_edit", SERVER)


def edits(*pairs) -> list[dict]:
    return [{"old_text": a, "new_text": b} for a, b in pairs]


def test_each_edit_applies_once_to_the_file_as_read(server):
    assert server.apply_edits(FILE, edits(("line two", "line 2"))) == FILE.replace("line two", "line 2")
    # Each old text is found in the file as read: a new text that holds
    # another old text is not edited again.
    got = server.apply_edits(FILE, edits(("line one", "line three!"), ("line three", "3")))
    assert got == "# A\n\nline three!\nline two\n3\n"


@pytest.mark.parametrize("bad,why", [
    (edits(("line", "x")), "occurs 3 times"),
    (edits(("absent", "x")), "occurs 0 times"),
    (edits(("", "x")), "not empty"),
    (edits(("line one\nline", "x"), ("one\nline two", "y")), "overlap"),
    ([], "1 to 50"),
    (edits(*[(f"x{i}", "y") for i in range(51)]), "1 to 50"),
    ([{"old_text": "line one", "new_text": "x", "more": 1}], "only"),
    ([{"old_text": "line one", "new_text": 1}], "not empty"),
    ("line one", "1 to 50"),
])
def test_edits_that_do_not_apply_are_refused(server, bad, why):
    with pytest.raises(server.EditError, match=why):
        server.apply_edits(FILE, bad)


# --- The guard on the route infra-github-edit.

@pytest.fixture
def world(tmp_path, monkeypatch):
    g = load("write_guard_edit", GUARD)
    gh = FakeGitHub()

    def get(path):
        status, found = gh.answer("GET", path)
        if status != 200:
            raise g.Refused("github")
        return found

    terms = tmp_path / "terms"
    terms.write_text("\n".join(TERMS) + "\n")
    ask = tmp_path / "ask"
    ask.write_text("iT3E/tnwks-agent-image\n")
    scanner = tmp_path / "betterleaks"
    scanner.write_text(f"#!{sys.executable}\nimport sys\nt = sys.stdin.read()\n"
                       "sys.exit(1 if 'PLANTED_KEY_FORM' in t else 0)\n")
    scanner.chmod(0o755)
    monkeypatch.setattr(g, "TERMS_FILE", str(terms))
    monkeypatch.setattr(g, "ASK_FILE", str(ask))
    gate = ask.with_name("gate")
    gate.write_text("# the gate list, empty here\n")
    monkeypatch.setattr(g, "GATE_FILE", str(gate))
    expected = tmp_path / "expected"
    expected.write_text("")
    monkeypatch.setattr(g, "EXPECTED_FILE", str(expected))
    monkeypatch.setattr(g, "BETTERLEAKS", str(scanner))
    monkeypatch.setattr(g, "get", get)
    guard = g.Guard()
    guard.resolve()
    return g, guard, gh


def edit_call(tool: str = "edit_file", **extra) -> bytes:
    args = {"owner": OWNER, "repo": "tnwks-ops", "branch": BRANCH, "path": PATH, "sha": blob(FILE),
            "message": "docs: a change", "edits": edits(("line two", "line 2"))}
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": {**args, **extra}}}).encode()


def verdict(world, body: bytes, route: str = "edit") -> str:
    g, guard, _ = world
    try:
        guard.check(f"/{route}", body, "false")
    except g.Refused as e:
        return e.rule
    return "admitted"


def test_a_clean_edit_passes(world):
    assert verdict(world, edit_call()) == "admitted"
    assert verdict(world, edit_call(branch="refs/heads/feat/x")) == "admitted"


@pytest.mark.parametrize("method", ["initialize", "tools/list", "notifications/initialized"])
def test_a_message_that_is_not_a_tool_call_passes(world, method):
    body = json.dumps({"jsonrpc": "2.0", "method": method, "params": {}}).encode()
    assert verdict(world, body) == "admitted"


def test_a_term_in_the_new_text_is_refused(world):
    assert verdict(world, edit_call(edits=edits(("line two", "zorblax")))) == "privacy"


def test_a_term_that_the_edit_makes_with_the_text_around_it_is_refused(world):
    """Neither text of the call holds the term: only the whole file does."""
    _, _, gh = world
    gh.files[("tnwks-ops", BRANCH, PATH)] = "zorb-\nlax\n"
    body = edit_call(sha=blob("zorb-\nlax\n"), edits=edits(("-\n", "")))
    assert b"zorblax" not in body
    assert verdict(world, body) == "privacy"


def test_a_key_form_elsewhere_in_the_file_is_refused(world):
    _, _, gh = world
    text = FILE + "x" * 9000 + " PLANTED_KEY_FORM\n"
    gh.files[("tnwks-ops", BRANCH, PATH)] = text
    assert verdict(world, edit_call(sha=blob(text))) == "secret"


@pytest.mark.parametrize("where", ["message", "branch", "path"])
def test_a_term_in_each_argument_is_refused(world, where):
    args = json.loads(edit_call())["params"]["arguments"]
    assert verdict(world, edit_call(**{where: args[where] + "-zorblax"})) == "privacy"


def test_a_file_that_is_not_the_blob_of_the_call_is_refused(world):
    assert verdict(world, edit_call(sha="b" * 40)) == "edit-sha"
    assert verdict(world, edit_call(sha="B" * 40)) == "edit-sha"
    assert verdict(world, edit_call(sha=None)) == "edit-sha"


@pytest.mark.parametrize("branch", ["main", "MAIN", "refs/heads/main", "", None])
def test_the_default_branch_is_refused(world, branch):
    assert verdict(world, edit_call(branch=branch)) == "default-branch"


@pytest.mark.parametrize("path", ["/docs/a.md", "../a.md", "docs//a.md", "docs/./a.md", "", None])
def test_a_path_that_is_not_plain_is_refused(world, path):
    assert verdict(world, edit_call(path=path)) == "edit-path"


def test_a_file_that_is_not_there_is_refused(world):
    assert verdict(world, edit_call(path="docs/none.md")) == "github"


@pytest.mark.parametrize("bad", [edits(("line", "x")), edits(("absent", "x")), [], edits(("line two", "line two"))])
def test_edits_that_do_not_apply_or_change_nothing_are_refused(world, bad):
    assert verdict(world, edit_call(edits=bad)) == "edit"


def test_an_ask_list_repository_takes_an_edit(world):
    _, _, gh = world
    gh.files[("tnwks-agent-image", BRANCH, PATH)] = FILE
    assert verdict(world, edit_call(repo="tnwks-agent-image")) == "admitted"
    assert verdict(world, edit_call(repo="tnwks-agent-image", branch="main")) == "default-branch"


def test_a_name_in_another_case_is_refused(world):
    assert verdict(world, edit_call(repo="TNWKS-Ops")) == "name"
    assert verdict(world, edit_call(owner="it3e")) == "name"


def test_a_mention_in_the_message_is_refused(world):
    assert verdict(world, edit_call(message="docs: thanks @someone")) == "mention"


@pytest.mark.parametrize("tool", ["create_or_update_file", "push_files", "Edit_File", "get_file_contents"])
def test_another_tool_on_the_edit_route_is_refused(world, tool):
    assert verdict(world, edit_call(tool=tool)) == "tool"


@pytest.mark.parametrize("route", ["write", "ask"])
def test_edit_file_on_another_route_is_refused(world, route):
    assert verdict(world, edit_call(), route=route) == "tool"


def test_the_guard_scans_the_file_that_the_server_writes(world, server, monkeypatch):
    """The same call: the text of the guard's last scan is the text that
    the server puts."""
    _, guard, gh = world
    scanned = []
    scan = guard.scan
    monkeypatch.setattr(guard, "scan", lambda texts: (scanned.append(texts), scan(texts))[1])
    body = edit_call(edits=edits(("line one", "line 1"), ("line three", "line 3")))
    assert verdict(world, body) == "admitted"
    monkeypatch.setattr(server, "call", lambda token, *a: gh.answer(*a))
    server.edit(json.loads(body)["params"]["arguments"], "t")
    assert scanned[-1] == [("file", gh.puts[-1]["text"])]


# --- The edit server.

@pytest.fixture
def edit_world(server, monkeypatch):
    gh = FakeGitHub()
    lines = []

    def call(token, method, path, body=None):
        gh.tokens.append(token)
        if not token:
            raise server.EditError("no token")
        return gh.answer(method, path, body)

    monkeypatch.setattr(server, "call", call)
    monkeypatch.setattr(server, "log", lines.append)
    return server, gh, lines


def run(edit_world, token: str = "t", **extra) -> dict:
    server, _, _ = edit_world
    return server.rpc(json.loads(edit_call(**extra)), token)


def test_the_server_writes_the_edit_with_the_blob_as_the_base(edit_world):
    _, gh, lines = edit_world
    answer = run(edit_world)["result"]
    assert "isError" not in answer
    (put,) = gh.puts
    assert put["sha"] == blob(FILE) and put["branch"] == BRANCH
    assert put["text"] == FILE.replace("line two", "line 2")
    assert answer["structuredContent"]["sha"] == blob(put["text"])
    assert lines == ["result=ok edits=1"]


@pytest.mark.parametrize("extra,why", [
    ({"branch": "main"}, "default branch"),
    ({"sha": "b" * 40}, "changed on the branch"),
    ({"edits": edits(("line", "x"))}, "occurs 3 times"),
    ({"edits": edits(("line two", "line two"))}, "would not change"),
    ({"path": "../a"}, "plain path"),
    ({"extra": 1}, "unknown keys"),
])
def test_the_server_refuses_on_its_own_too(edit_world, extra, why):
    _, gh, lines = edit_world
    answer = run(edit_world, **extra)["result"]
    assert answer["isError"] is True and why in answer["content"][0]["text"]
    assert gh.puts == []
    for line in lines:
        assert PATH not in line and "line two" not in line and "main" not in line


def test_a_write_that_github_refuses_asks_for_a_new_read(edit_world):
    _, gh, _ = edit_world
    gh.conflict = True
    answer = run(edit_world)["result"]
    assert answer["isError"] is True and "read it again" in answer["content"][0]["text"]


def test_no_token_writes_nothing(edit_world):
    _, gh, _ = edit_world
    answer = run(edit_world, token="")["result"]
    assert answer["isError"] is True and "no token" in answer["content"][0]["text"]
    assert gh.puts == []


@pytest.mark.parametrize("header,token", [
    ("Bearer abc123", "abc123"), (None, ""), ("", ""), ("Basic abc", ""), ("Bearer pending", ""),
    ("Bearer a b", ""), ("Bearer ", ""),
])
def test_the_token_is_the_bearer_of_the_proxy(server, header, token):
    assert server.bearer(header) == token


def test_the_server_answers_mcp_over_http_with_the_token_of_the_request(edit_world):
    server, gh, _ = edit_world
    httpd = server.http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        def post(body, headers=None, path="/mcp"):
            c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=5)
            c.request("POST", path, body=body, headers={"Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            data = r.read()
            c.close()
            return r.status, (json.loads(data) if data else None)

        status, doc = post(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
        assert status == 200 and [t["name"] for t in doc["result"]["tools"]] == ["edit_file"]
        assert post(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))[0] == 202
        assert post(json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}]))[0] == 400
        assert post(b"{}", path="/other")[0] == 404
        status, doc = post(edit_call(), {"Authorization": "Bearer from-proxy"})
        assert status == 200 and "isError" not in doc["result"]
        assert gh.tokens[-1] == "from-proxy"
        status, doc = post(edit_call())
        assert doc["result"]["isError"] is True and gh.tokens[-1] == ""
    finally:
        httpd.shutdown()


def test_the_server_listens_on_the_loopback_by_default(server):
    assert server.LISTEN == "127.0.0.1"


# --- The pod: the edit server beside the code host server.

def docs(path: Path) -> list[dict]:
    yaml = pytest.importorskip("yaml")
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def test_the_edit_server_mounts_no_secret_and_listens_on_the_loopback():
    (dep,) = [d for d in docs(MCP_APP / "deployment.yaml") if d["kind"] == "Deployment"]
    spec = dep["spec"]["template"]["spec"]
    by = {c["name"]: c for c in spec["containers"]}
    edit = by["edit"]
    assert edit["command"] == ["python3", "-I", "/app/server.py"]
    env = {e["name"]: e.get("value") for e in edit["env"]}
    assert env["LISTEN"] == "127.0.0.1" and env["PORT"] == "8083"
    assert "ports" not in edit
    assert [m["name"] for m in edit["volumeMounts"]] == ["edit-app"]
    secrets = {v["name"] for v in spec["volumes"] if "secret" in v}
    assert secrets == {"token"}
    holders = [c["name"] for c in spec["containers"] if any(m["name"] == "token" for m in c.get("volumeMounts", []))]
    assert holders == ["proxy"]
    assert edit["securityContext"]["readOnlyRootFilesystem"] is True
    assert edit["securityContext"]["runAsUser"] != 0
    proxy_env = {e["name"]: e.get("value") for e in by["proxy"]["env"]}
    assert proxy_env["GITHUB_MCP_EDIT_UPSTREAM"] == "127.0.0.1:8083"


def test_the_configmap_of_the_edit_server_is_its_file():
    (kust,) = docs(MCP_APP / "kustomization.yaml")
    gens = {g["name"]: g for g in kust["configMapGenerator"]}
    assert gens["github-edit"]["files"] == ["server.py=./edit/server.py"]


def test_the_proxy_sets_the_token_on_edit_as_on_mcp():
    text = (MCP_APP / "proxy/default.conf.template").read_text()

    def block(location: str) -> list[str]:
        m = re.search(r"location = " + re.escape(location) + r" \{\n(.*?)\n    \}\n", text, re.DOTALL)
        assert m, location
        return [x.strip() for x in m[1].splitlines() if x.strip() and not x.strip().startswith("#")]

    mcp, edit = block("/mcp"), block("/edit")
    assert edit == [x.replace("${GITHUB_MCP_UPSTREAM}", "${GITHUB_MCP_EDIT_UPSTREAM}") for x in mcp]
    assert 'proxy_set_header Authorization "Bearer $github_mcp_token";' in edit
