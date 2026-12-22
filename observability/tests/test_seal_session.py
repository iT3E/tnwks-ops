"""The session of the seal (docs/apps/seal.md; effort 0012 of tnwks-coe, task
2.4): the two hops of the refresher, its rights, and the one container that
gets the session.

The credentials here are made up, or are the example of the AWS documentation.
No test calls AWS.
"""

import base64
import configparser
import datetime
import importlib.util
import io
import re
import sys
import urllib.error
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
APP = INFRA / "seal-session/app"
SHARED = ROOT / "kubernetes/apps/security/aws-credentials/app/scripts/refresh.py"
SETTINGS = ROOT / "kubernetes/clusters/wsl/cluster-settings.yaml"
NOW = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
FIRST = {"AccessKeyId": "first-id", "SecretAccessKey": "first-made-up", "SessionToken": "first-session"}
SECOND = {"AccessKeyId": "second-id", "SecretAccessKey": "second-made-up", "SessionToken": "second/session+=="}
ANSWER = """<AssumeRoleResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/"><AssumeRoleResult>
<AssumedRoleUser><Arn>arn</Arn></AssumedRoleUser><Credentials><AccessKeyId>second-id</AccessKeyId>
<SecretAccessKey>second-made-up</SecretAccessKey><SessionToken>second/session+==</SessionToken>
<Expiration>2026-12-22T13:00:00Z</Expiration></Credentials></AssumeRoleResult></AssumeRoleResponse>"""

REFUSAL = """<ErrorResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/"><Error><Code>AccessDenied</Code>
<Message>text-of-aws</Message></Error></ErrorResponse>"""


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def seal(monkeypatch):
    monkeypatch.setitem(sys.modules, "aws_credentials", load("aws_credentials", SHARED))
    return load("seal_session", APP / "scripts/seal_session.py")


def cronjob() -> dict:
    (cron,) = docs(APP / "cronjob.yaml")
    return cron


def pod() -> dict:
    return cronjob()["spec"]["jobTemplate"]["spec"]["template"]["spec"]


def env() -> dict:
    return {e["name"]: e.get("value") for e in pod()["containers"][0]["env"]}


# ---- the two hops ----


def test_the_signature_is_the_one_of_the_aws_documentation(seal):
    """The worked example of Signature Version 4: ListUsers of IAM, 2015-08-30."""
    creds = {"AccessKeyId": "AKIDEXAMPLE", "SecretAccessKey": "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"}
    headers = seal.signed_headers(creds, method="GET", host="iam.amazonaws.com",
                                  query="Action=ListUsers&Version=2010-05-08", body=b"", region="us-east-1",
                                  service="iam", now=datetime.datetime(2015, 8, 30, 12, 36, tzinfo=datetime.UTC))
    assert headers["authorization"].endswith(
        "SignedHeaders=content-type;host;x-amz-date, "
        "Signature=5d672d79c15b13162d9279b0855cfba6789a8edb4c82c400e06b5924a6f2b5d7")


def test_the_second_hop_asks_for_the_seal_role_with_the_first_session(seal, monkeypatch):
    seen = []

    def urlopen(request, timeout):
        seen.append(request)
        return io.BytesIO(ANSWER.encode())

    monkeypatch.setattr(seal.urllib.request, "urlopen", urlopen)
    creds = seal.assume_role(FIRST, env()["SEAL_ROLE_ARN"], "us-west-2", 3600, NOW)
    assert creds == {**SECOND, "Expiration": "2026-12-22T13:00:00Z"}
    (request,) = seen
    assert (request.full_url, request.method) == ("https://sts.us-west-2.amazonaws.com/", "POST")
    body = dict(seal.urllib.parse.parse_qsl(request.data.decode()))
    assert body == {"Action": "AssumeRole", "Version": "2011-06-15", "RoleArn": env()["SEAL_ROLE_ARN"],
                    "RoleSessionName": "seal-agents-infra", "DurationSeconds": "3600"}
    assert request.get_header("X-amz-security-token") == "first-session"
    assert "x-amz-security-token" in request.get_header("Authorization")


@pytest.mark.parametrize(("answer", "code"), [
    (REFUSAL, "AccessDenied"),
    ("no xml", "None"),
])
def test_a_refused_hop_gives_the_code_and_no_text(seal, monkeypatch, answer, code):
    def urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(answer.encode()))

    monkeypatch.setattr(seal.urllib.request, "urlopen", urlopen)
    with pytest.raises(RuntimeError) as error:
        seal.assume_role(FIRST, "arn", "us-west-2", 3600, NOW)
    assert str(error.value) == f"AssumeRole failed: status 403, code {code}"


@pytest.mark.parametrize("answer", [
    "<AssumeRoleResponse/>", ANSWER.replace("<SessionToken>second/session+==</SessionToken>", "")])
def test_a_session_that_is_not_whole_is_a_fault(seal, monkeypatch, answer):
    monkeypatch.setattr(seal.urllib.request, "urlopen", lambda request, timeout: io.BytesIO(answer.encode()))
    with pytest.raises(RuntimeError, match="no whole session"):
        seal.assume_role(FIRST, "arn", "us-west-2", 3600, NOW)


def test_a_run_writes_the_second_session_only_and_prints_no_value(seal, monkeypatch, capsys, tmp_path):
    for name, value in env().items():
        monkeypatch.setenv(name, value or "agents-infra")
    monkeypatch.setenv("PROFILE_ARN", "arn-of-the-profile")
    (tmp_path / "tls.crt").write_text("made up")
    monkeypatch.setattr(seal, "CERTIFICATE", str(tmp_path))
    end = datetime.datetime(2099, 1, 1, tzinfo=datetime.UTC)
    monkeypatch.setattr(seal.aws, "certificate_not_after", lambda pem: end)
    monkeypatch.setattr(seal.aws, "fetch_helper", lambda: None)
    monkeypatch.setattr(seal.aws, "session", lambda entry: FIRST)
    monkeypatch.setattr(seal.urllib.request, "urlopen", lambda request, timeout: io.BytesIO(ANSWER.encode()))
    written = []
    monkeypatch.setattr(seal.aws, "patch", lambda path, body: written.append((path, body)))
    seal.main()
    ((path, body),) = written
    assert path == "/api/v1/namespaces/agents-infra/secrets/seal-session"
    assert list(body["data"]) == ["credentials"]
    file = configparser.ConfigParser()
    file.read_string(base64.b64decode(body["data"]["credentials"]).decode())
    assert file.sections() == ["default"]
    assert dict(file["default"]) == {"aws_access_key_id": SECOND["AccessKeyId"],
                                     "aws_secret_access_key": SECOND["SecretAccessKey"],
                                     "aws_session_token": SECOND["SessionToken"]}
    # A patch of the annotations keeps the two that Flux made.
    assert set(body["metadata"]["annotations"]) == {
        "agents.home.arpa/expires", "agents.home.arpa/certificate-not-after"}
    out = "".join(capsys.readouterr())
    assert out.startswith("seal-session result=ok expires=2026-12-22T13:00:00Z certificate_ends=2099-01-01")
    for value in (*FIRST.values(), *SECOND.values()):
        assert value not in out


# ---- the job and its rights ----


def test_the_job_waits_for_the_certificate_and_the_profile():
    """Suspended, or whole: with no certificate each run would fail."""
    listed = yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    settings = yaml.safe_load(SETTINGS.read_text())["data"]
    whole = "./secret-certificate.sops.yaml" in listed and bool(settings.get("RA_SOPS_SEAL_PROFILE_ARN"))
    assert cronjob()["spec"]["suspend"] is not whole
    assert settings["RA_SOPS_SEAL_ROLE_ARN"].endswith(":role/tnwks-rolesanywhere-sops-seal")
    assert env()["ROLE_ARN"] == "${RA_SOPS_SEAL_ROLE_ARN}"


def test_the_session_is_new_well_before_it_ends():
    minutes = sorted(int(m) for m in cronjob()["spec"]["schedule"].split()[0].split(","))
    gaps = [b - a for a, b in zip(minutes, [*minutes[1:], minutes[0] + 60], strict=True)]
    assert int(env()["SEAL_SESSION_SECONDS"]) == 3600
    assert 3 * max(gaps) * 60 < 3600
    assert int(env()["SESSION_SECONDS"]) == 900


def test_the_job_runs_the_helper_of_the_security_refresher():
    (other,) = docs(SHARED.parents[1] / "cronjob.yaml")
    container = other["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]
    theirs = {e["name"]: e.get("value") for e in container["env"]}
    for name in ("HELPER_VERSION", "HELPER_URL", "HELPER_SHA256"):
        assert env()[name] == theirs[name]
    assert pod()["containers"][0]["image"] == container["image"]


def test_the_account_may_patch_the_one_secret_only():
    account, role, binding = docs(APP / "rbac.yaml")
    assert role["rules"] == [{"apiGroups": [""], "resources": ["secrets"], "resourceNames": ["seal-session"],
                              "verbs": ["patch"]}]
    assert binding["subjects"] == [{"kind": "ServiceAccount", "name": account["metadata"]["name"]}]
    assert pod()["serviceAccountName"] == account["metadata"]["name"] == "seal-session"


def test_the_job_reaches_aws_and_the_api_server_only():
    (policy,) = docs(APP / "networkpolicy.yaml")
    assert "ingress" not in policy["spec"]
    names = {n["matchName"] for r in policy["spec"]["egress"] for n in r.get("toFQDNs", [])}
    assert names == {"rolesanywhere.amazonaws.com", "rolesanywhere.us-west-2.amazonaws.com",
                     "sts.us-west-2.amazonaws.com"}
    (dns,) = [r["toPorts"][0]["rules"]["dns"] for r in policy["spec"]["egress"] if "rules" in r.get("toPorts", [{}])[0]]
    assert {n["matchName"] for n in dns} == names
    assert re.search(r"https://([^/]+)/", env()["HELPER_URL"]).group(1) in names


# ---- who gets the session ----


def test_flux_makes_the_secret_once_and_a_new_session_restarts_nothing():
    (secret,) = docs(APP / "secret-session.yaml")
    assert secret["stringData"] == {"credentials": "pending"}
    assert secret["metadata"]["annotations"] == {"kustomize.toolkit.fluxcd.io/ssa": "IfNotPresent",
                                                 "reloader.stakater.com/ignore": "true"}


def test_only_the_gateway_container_gets_the_session():
    (agent,) = [d for d in docs(INFRA / "agent/app/deployment.yaml") if d["kind"] == "Deployment"]
    spec = agent["spec"]["template"]["spec"]
    (volume,) = [v for v in spec["volumes"] if v.get("secret", {}).get("secretName") == "seal-session"]
    # Optional: the agent starts when the Secret is not there.
    assert volume["secret"]["optional"] is True
    assert volume["secret"]["items"] == [{"key": "credentials", "path": "credentials"}]
    mounts = {c["name"]: c.get("volumeMounts", []) for c in [*spec["initContainers"], *spec["containers"]]}
    having = {name for name, list_ in mounts.items() if volume["name"] in {m["name"] for m in list_}}
    assert having == {"agent"}
    # The rest of its list is the list of the steps before it.
    own = [m for m in mounts["agent"] if not m["name"].startswith("seal-")]
    assert own == mounts["official-plugins"]
    (mount,) = [m for m in mounts["agent"] if m["name"] == volume["name"]]
    assert mount == {"name": "seal-session", "mountPath": "/var/run/seal-session", "readOnly": True}


def test_no_other_manifest_names_the_two_secrets():
    names = re.compile(r"(?:secretName|name): (?:seal-session|seal-session-certificate)$", re.MULTILINE)
    having = {p.relative_to(INFRA).parts[0] for p in INFRA.rglob("*.yaml")
              if ".sops." not in p.name and names.search(p.read_text())}
    assert having == {"agent", "seal-session"}
