"""The token job of the App of the infra agent (docs/apps/github-token.md;
Design Doc of effort 0007, section 5.11; ADR-049).

The job of infra is a copy of the job of main (test_main_github_token.py),
with three changes, which this file holds:

- the App is the App of infra, with its own key;
- each token reaches each repository of the installation: the job asks for
  no repository list, and fails when the token comes back for another
  selection than the installation;
- two containers run the same script: the token of the code host server
  (the write set, behind the write guard), and a read token for the write
  guard, each into its own Secret.

The script runs against the fake API of the code host and the API server
of test_main_github_token.py, on loopback, with throwaway keys. The tests
need openssl on the PATH; without it they are skipped, except in CI.
"""

from __future__ import annotations

import base64
import difflib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml
from test_main_github_token import KUBE_MEDIA, MARKER, TOKEN, docs, keys, needs_openssl, openssl  # noqa: F401
from test_main_github_token import Fake as MainFake

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
FOLDER = INFRA / "github-token"
APP = FOLDER / "app"
JOB = APP / "scripts/github_token.py"
MAIN_JOB = ROOT / "kubernetes/apps/ai/agents/main/github-token/app/scripts/github_token.py"
KEY_SECRET = APP / "secret.sops.yaml"
REPOSITORY = "iT3E/tnwks-ops"
APP_ID = "6002650"
# The ceiling of drift: the permissions that the owner installed the App
# with, kept on purpose (Design Doc of effort 0007, section 4.2.8), and
# Workflows write, which the owner granted for the pushes of a workflow
# file on a branch (the write guard holds the merge, merge-workflow-review).
# No Administration or Secrets.
INSTALLED = {"actions": "write", "checks": "write", "contents": "write", "deployments": "read", "issues": "write",
             "merge_queues": "write", "metadata": "read", "packages": "read", "pages": "read",
             "pull_requests": "write", "repository_creation": "write", "repository_projects": "write",
             "statuses": "read", "workflows": "write"}
# The token of the code host server: the write set of the design (section
# 4.2.8), behind the write guard.
SERVER = {"metadata": "read", "contents": "write", "pull_requests": "write", "actions": "write", "issues": "write",
          "checks": "read", "statuses": "read", "workflows": "write"}
# The read token of the write guard.
GUARD = {"metadata": "read", "contents": "read", "pull_requests": "read", "actions": "read", "checks": "read",
         "statuses": "read"}
CONTAINERS = {"token": (SERVER, "github-mcp-app-token", "GITHUB_MCP_TOKEN"),
              "guard-token": (GUARD, "github-guard-token", "GITHUB_GUARD_TOKEN")}


class Fake(MainFake):
    """The fake of main, with the App of infra, an installation of each
    repository, and the two Secrets of agents-infra."""

    def __init__(self, public: bytes, tmp: Path, want: dict) -> None:
        super().__init__(public, tmp)
        self.install = {"id": 42, "permissions": dict(INSTALLED), "repository_selection": "all"}
        self.token = {"token": TOKEN, "permissions": dict(want), "repository_selection": "all"}

    def handler(self):
        fake = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, code: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_any(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                fake.calls.append((method, self.path, dict(self.headers), body))
                path, auth = self.path, self.headers.get("Authorization", "")
                for key, code in fake.status.items():
                    if key in path:
                        return self.answer(code, {"message": MARKER})
                if path.startswith("/api/"):
                    accept = {a.split(";")[0].strip() for a in self.headers.get("Accept", "*/*").split(",")}
                    if not accept & KUBE_MEDIA:
                        return self.answer(406, {"message": MARKER})
                if path == f"/repos/{REPOSITORY}/installation" and method == "GET":
                    if not fake.check_jwt(auth):
                        return self.answer(401, {"message": MARKER})
                    return self.answer(200, fake.install)
                if path == "/app/installations/42/access_tokens" and method == "POST":
                    if not fake.check_jwt(auth):
                        return self.answer(401, {"message": MARKER})
                    until = time.gmtime(time.time() + fake.life)
                    return self.answer(201, {**fake.token, "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", until)})
                if re.fullmatch(r"/api/v1/namespaces/agents-infra/secrets/github-(mcp-app|guard)-token", path) \
                        and method == "PUT":
                    if auth != "Bearer sa-token":
                        return self.answer(401, {})
                    return self.answer(200, body)
                return self.answer(404, {"message": MARKER})

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

            def do_PUT(self):
                self.handle_any("PUT")

        return H


def cron() -> dict:
    (c,) = docs(APP / "cronjob.yaml")
    return c


def pod() -> dict:
    return cron()["spec"]["jobTemplate"]["spec"]["template"]["spec"]


def container(name: str) -> dict:
    (c,) = [c for c in pod()["containers"] if c["name"] == name]
    return c


@pytest.fixture(params=list(CONTAINERS))
def job(request, tmp_path, keys):  # noqa: F811
    name = request.param
    want, secret, key = CONTAINERS[name]
    public = openssl("pkey", "-pubout", data=keys["rsa2048"].read_bytes())
    fake = Fake(public, tmp_path, want)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), fake.handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sa = tmp_path / "sa"
    sa.mkdir()
    (sa / "token").write_text("sa-token\n")
    manifest = {e["name"]: e["value"] for e in container(name)["env"] if "value" in e}
    port = server.server_address[1]
    env = {"PATH": os.environ["PATH"], **manifest,
           "GITHUB_APP_ID": "123456", "GITHUB_APP_KEY_FILE": str(keys["rsa2048"]),
           "GITHUB_API": f"http://127.0.0.1:{port}", "POD_NAMESPACE": "agents-infra",
           "KUBERNETES_SERVICE_HOST": "127.0.0.1", "KUBERNETES_SERVICE_PORT": str(port),
           "KUBE_API_SCHEME": "http", "KUBE_SA_DIR": str(sa)}

    def go(**extra) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(JOB)], env={**env, **extra}, capture_output=True,
                              text=True, timeout=60, check=False)

    yield fake, go, (want, secret, key)
    server.shutdown()


def puts(fake: Fake) -> list[dict]:
    return [body for method, _, _, body in fake.calls if method == "PUT"]


@needs_openssl
def test_each_container_writes_its_token_for_each_repository_into_its_secret(job):
    fake, go, (want, secret, key) = job
    result = go()
    assert result.returncode == 0, result.stdout + result.stderr
    (line,) = result.stdout.splitlines()
    assert re.fullmatch(rf"github-token result=ok secret={secret} expires=\d{{4}}-\d\d-\d\dT\d\d:\d\d:\d\dZ", line)
    assert TOKEN not in result.stdout + result.stderr
    # No repository list: the token reaches each repository of the
    # installation.
    (ask,) = [body for method, _, _, body in fake.calls if method == "POST"]
    assert ask == {"permissions": want}
    (body,) = puts(fake)
    assert (body["metadata"]["name"], body["metadata"]["namespace"]) == (secret, "agents-infra")
    assert body["data"] == {key: base64.b64encode(TOKEN.encode()).decode()}
    (ks,) = docs(FOLDER / "ks.yaml")
    assert body["metadata"]["labels"] == {
        "app.kubernetes.io/name": "github-token",
        "kustomize.toolkit.fluxcd.io/name": ks["metadata"]["name"],
        "kustomize.toolkit.fluxcd.io/namespace": ks["metadata"]["namespace"]}


@needs_openssl
@pytest.mark.parametrize(("change", "step", "detail"), [
    ({"token": {"permissions": {"metadata": "read", "administration": "write"}}}, "token",
     "permissions=not-as-asked"),
    ({"token": {"permissions": {"metadata": "read", "contents": "write"}}}, "token", "permissions=not-as-asked"),
    ({"token": {"repository_selection": "selected"}}, "token", "repositories=not-as-installed"),
    ({"token": {"token": ""}}, "token", "token=missing"),
    ({"life": 7200}, "token", "expires=out-of-range"),
    ({"install": {"permissions": {"metadata": "read"}}}, "installation", "permissions=less-than-asked"),
    ({"status": {"/access_tokens": 422}}, "token", "status=422"),
    ({"status": {"/secrets/": 403}}, "secret", "status=403"),
])
def test_the_job_fails_closed_and_prints_no_answer(job, change, step, detail):
    fake, go, _ = job
    for name, value in change.items():
        if isinstance(getattr(fake, name), dict) and name != "status":
            getattr(fake, name).update(value)
        else:
            setattr(fake, name, value)
    result = go()
    assert result.returncode == 1
    assert result.stdout.splitlines() == [f"github-token result=failed step={step} {detail}"]
    assert MARKER not in result.stdout + result.stderr and TOKEN not in result.stdout + result.stderr
    if step != "secret":
        assert puts(fake) == []


@needs_openssl
def test_a_wider_installation_is_drift_and_the_token_stays_narrow(job):
    fake, go, (want, _, _) = job
    # A right past the ceiling.
    fake.install["permissions"].update({"administration": "write"})
    result = go()
    assert result.returncode == 0, result.stdout
    assert result.stdout.splitlines()[0] == "github-token result=drift what=permissions"
    (ask,) = [body for method, _, _, body in fake.calls if method == "POST"]
    assert ask == {"permissions": want}


@needs_openssl
def test_an_installation_of_some_repositories_gives_a_token_of_the_same_repositories(job):
    fake, go, _ = job
    fake.install["repository_selection"] = "selected"
    fake.token["repository_selection"] = "selected"
    assert go().returncode == 0


# The manifests.

def test_the_tokens_ask_for_the_permissions_of_the_design():
    assert [c["name"] for c in pod()["containers"]] == list(CONTAINERS)
    for name, (want, secret, key) in CONTAINERS.items():
        c = container(name)
        env = {e["name"]: e.get("value") for e in c["env"]}
        assert env["GITHUB_APP_ID"] == APP_ID
        assert dict(x.split(":") for x in env["GITHUB_APP_INSTALLED"].split(",")) == INSTALLED
        assert dict(x.split(":") for x in env["GITHUB_APP_PERMISSIONS"].split(",")) == want
        assert env["GITHUB_REPOSITORY"] == REPOSITORY
        assert (env["TOKEN_SECRET"], env["TOKEN_KEY"]) == (secret, key)
        assert not [e for e in c["env"] if "valueFrom" in e and "secretKeyRef" in e["valueFrom"]]
        assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"]}}
        assert c["command"] == ["python3", "/app/github_token.py"]
    # The server token writes Contents, Pull requests, Issues, Actions (the
    # rerun of a pull request run, rule 7) and Workflows (a workflow file on
    # a branch; the merge needs the review of the owner, rule 3) only,
    # behind the write guard; the token of the guard reads only.
    assert {k for k, v in SERVER.items() if v == "write"} == {"contents", "pull_requests", "issues", "actions",
                                                              "workflows"}
    assert all(v == "read" for v in GUARD.values())
    assert all(INSTALLED.get(k) in ("read", "write") and (v == "read" or INSTALLED[k] == "write")
               for k, v in SERVER.items())
    # Never a right past the design: no Administration or Secrets.
    assert not {"administration", "secrets"} & set(INSTALLED)


def test_only_the_job_mounts_the_key():
    (vol,) = [v for v in pod()["volumes"] if "secret" in v]
    assert vol["secret"]["secretName"] == "infra-github-app"
    holders = [str(p.relative_to(ROOT)) for p in (ROOT / "kubernetes").rglob("*.yaml")
               if "infra-github-app" in p.read_text() and p.parent != APP]
    assert holders == []
    for c in pod()["containers"]:
        assert {"name": "github-app", "mountPath": "/github-app", "readOnly": True} in c["volumeMounts"]


def test_the_account_updates_the_two_secrets_by_name_and_nothing_else():
    by = {(d["kind"], d["metadata"]["name"]): d for d in docs(APP / "rbac.yaml")}
    assert by[("Role", "github-token")]["rules"] == [
        {"apiGroups": [""], "resources": ["secrets"], "resourceNames": ["github-mcp-app-token", "github-guard-token"],
         "verbs": ["update"]}]
    assert pod()["serviceAccountName"] == "github-token"


def test_flux_makes_each_token_secret_once_and_the_job_owns_it():
    made = {d["metadata"]["name"]: d for d in docs(APP / "secret-token.yaml")}
    assert set(made) == {"github-mcp-app-token", "github-guard-token"}
    for _, secret, key in CONTAINERS.values():
        assert made[secret]["metadata"]["annotations"] == {"kustomize.toolkit.fluxcd.io/ssa": "IfNotPresent"}
        assert made[secret]["stringData"] == {key: "pending"}


def test_the_script_is_the_script_of_main_but_for_the_repositories():
    """The copy differs from the job of main only in its Flux owner and the
    repositories of the token, as the docstring of this file says."""
    def code(path: Path) -> list[str]:
        text = path.read_text()
        return [x for x in text[text.index("from __future__"):].splitlines()
                if x.strip() and not x.strip().startswith("#")]
    changed = [x for x in difflib.unified_diff(code(MAIN_JOB), code(JOB), lineterm="", n=0)
               if x[:1] in "+-" and x[:3] not in ("---", "+++")]
    assert changed == [
        '-FLUX_OWNER = {"kustomize.toolkit.fluxcd.io/name": "agents-main-github-token",',
        '+FLUX_OWNER = {"kustomize.toolkit.fluxcd.io/name": "agents-infra-github-token",',
        '-    if install.get("repository_selection") != "selected":',
        '-        drift.append("repositories")',
        '-                 {"repositories": [repo], "permissions": want}, step="token")',
        '+                 {"permissions": want}, step="token")',
        '-    names = [r.get("full_name", "").lower() for r in token.get("repositories") or []]',
        '-    if names != [repository.lower()]:',
        '-        raise Failed("token", "repositories=not-as-asked")',
        '-    if token.get("repository_selection") not in (None, "selected"):',
        '-        raise Failed("token", "repositories=not-as-asked")',
        '+    if token.get("repository_selection") != install.get("repository_selection"):',
        '+        raise Failed("token", "repositories=not-as-installed")',
    ]


def test_the_folder_builds(tmp_path):
    kubectl = shutil.which("kubectl")
    if kubectl is None:
        if os.environ.get("CI"):
            pytest.fail("no kubectl")
        pytest.skip("no kubectl here")
    out = subprocess.run([kubectl, "kustomize", str(APP)], capture_output=True, text=True, check=True).stdout
    kinds = sorted((d["kind"], d["metadata"]["name"]) for d in yaml.safe_load_all(out) if d)
    assert [k for k in kinds if k[0] != "ConfigMap"] == sorted([
        ("CiliumNetworkPolicy", "github-token"), ("CronJob", "github-token"), ("Role", "github-token"),
        ("RoleBinding", "github-token"), ("Secret", "github-mcp-app-token"), ("Secret", "github-guard-token"),
        ("Secret", "infra-github-app"), ("ServiceAccount", "github-token")])
    (cm,) = [d for d in yaml.safe_load_all(out) if d and d["kind"] == "ConfigMap"]
    assert cm["data"]["github_token.py"] == JOB.read_text()
