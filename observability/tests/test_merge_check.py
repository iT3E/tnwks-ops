"""The merge check in this repository (docs/apps/merge-check.md, effort 0011).

- The schedule (scripts/merge_check_schedule.py) calls the run receiver with
  one key for each slot of 5 minutes, calls again with the same key when no
  answer came, fails on a failed run, never prints the token or a reason;
- its CronJob holds the token of the run receiver and no other Secret, with
  a service account that has no token and no role, and a network policy to
  the run receiver only;
- the Job template of the agent sets the values of the owner decisions, takes
  the privacy terms from one key of one Secret, and uses the providers that
  the admission policy names;
- the providers job asks the reviewer App for the list of the merge check,
  with the key file that it mounts, and leaves the list of the reviewer;
- the profile and the sandbox policy allow the calls of the merge check on
  this repository only;
- the tier file names files that are on this branch.
"""

import http.server
import importlib.util
import json
import re
import subprocess
import threading
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/ai/agents/workflows/run-receiver/app"
ADMISSION = ROOT / "kubernetes/apps/ai/agents/workflows/run-receiver/admission/admissionpolicy.yaml"
SCRIPT = APP / "scripts/merge_check_schedule.py"
# The public repositories of the rollout of design 0011 v1.3, each with its tier file on main.
NEW_REPOSITORIES = ("app-repo-template", "tnwks-model-bridge", "tnwks-workflow-agents", "tnwks-host-mcp", "tnwks-vault-mcp", "tnwks-diagram-mcp", "tnwks-calendar-mcp", "tnwks-sandbox-image", "tnwks-git-gate", "tnwks-mealie-mcp")
# A public repository with a tier file and no review ruleset: the merge check posts there and reviews nothing.
GATE_ONLY_REPOSITORIES = ("tnwks-ski-planner",)
IMAGE = re.compile(r"ghcr\.io/it3e/tnwks-workflow-agents:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}")
TOKEN = "t" * 40


def load_script():
    spec = importlib.util.spec_from_file_location("merge_check_schedule", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def docs(path):
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def one(path, kind, name=None):
    found = [d for d in docs(path) if d["kind"] == kind and (name is None or d["metadata"]["name"] == name)]
    assert len(found) == 1, (path, kind, name)
    return found[0]


class Receiver:
    """A run receiver that answers each POST /runs from a list, and keeps the calls."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.calls.append((self.path, self.headers.get("Authorization"), body))
                code, answer = outer.answers.pop(0)
                data = json.dumps(answer).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()


@pytest.fixture
def receiver():
    made = []

    def make(answers):
        r = Receiver(answers)
        made.append(r)
        return r

    yield make
    for r in made:
        r.close()


NOW = datetime(2026, 12, 17, 7, 53, 12, tzinfo=UTC)


def run(receiver_url, capsys, **env):
    module = load_script()
    environ = {"RUN_RECEIVER_TOKEN": TOKEN, "RUN_RECEIVER_URL": receiver_url, "WAIT_SECONDS": "10", **env}
    code = module.main(environ, now=NOW, pause=0)
    return code, capsys.readouterr().out


def test_the_key_names_the_slot_of_5_minutes():
    module = load_script()
    assert module.slot_key(NOW) == "merge-check-20261217T0750"
    assert module.slot_key(datetime(2026, 12, 17, 23, 59, 59, tzinfo=UTC)) == "merge-check-20261217T2355"


def test_a_good_run_prints_each_head_with_no_reason_and_no_token(receiver, capsys):
    output = {"status": "done", "lines": ["iT3E/tnwks-ops#7 abcdef1: success: five false flags",
                                          "iT3E/tnwks-ops#8 1234567: action_required: rule 4: .github/x"]}
    r = receiver([(200, {"status": "succeeded", "output": output})])
    code, out = run(r.url, capsys)
    assert code == 0
    [(path, auth, body)] = r.calls
    assert path == "/runs" and auth == f"Bearer {TOKEN}"
    assert body == {"agent": "merge-check", "input": {"repos": ["iT3E/tnwks-ops"]},
                    "key": "merge-check-20261217T0750", "wait": True}
    assert out.splitlines() == ["merge-check-schedule result=ok key=merge-check-20261217T0750 heads=2",
                                "iT3E/tnwks-ops#7 abcdef1: success", "iT3E/tnwks-ops#8 1234567: action_required"]
    assert TOKEN not in out


@pytest.mark.parametrize(("code", "answer", "status"), [
    (502, {"status": "failed", "error": "the merge check could not finish: 1 head(s) had an error"}, "failed"),
    (504, {"status": "timed_out", "error": "deadline"}, "timed_out"),
    (202, {"status": "running"}, "running"),
    (401, {"error": "token"}, "401"),
])
def test_a_run_that_did_not_succeed_fails_the_job(receiver, capsys, code, answer, status):
    r = receiver([(code, answer)])
    exit_code, out = run(r.url, capsys)
    assert exit_code == 1
    assert len(r.calls) == 1, "a failed run is not tried again in the same slot"
    assert f"merge-check-schedule result=failed key=merge-check-20261217T0750 status={status}" in out
    assert TOKEN not in out


def test_no_answer_calls_again_with_the_same_key(receiver, capsys):
    r = receiver([(503, {"error": "api"}), (200, {"status": "succeeded", "output": {"lines": []}})])
    code, out = run(r.url, capsys)
    assert code == 0
    assert [c[2]["key"] for c in r.calls] == ["merge-check-20261217T0750"] * 2
    assert "heads=0" in out


def test_three_calls_with_no_answer_fail(receiver, capsys):
    r = receiver([(503, {})] * 3)
    code, out = run(r.url, capsys)
    assert code == 1 and len(r.calls) == 3
    assert "result=failed" in out


@pytest.mark.parametrize("env", [{"RUN_RECEIVER_TOKEN": ""}, {"RUN_RECEIVER_TOKEN": "short"},
                                 {"MERGE_CHECK_REPOSITORIES": " , "}, {"WAIT_SECONDS": "x"}])
def test_a_config_error_exits_2_with_no_call(receiver, capsys, env):
    r = receiver([])
    code, out = run(r.url, capsys, **env)
    assert code == 2 and not r.calls
    assert out.strip() == "merge-check-schedule result=failed step=config"


def test_the_schedule_holds_only_the_token_of_the_run_receiver():
    cron = one(APP / "merge-check-schedule.yaml", "CronJob", "merge-check-schedule")
    assert cron["spec"]["schedule"] == "*/5 * * * *"
    assert cron["spec"]["concurrencyPolicy"] == "Forbid"
    pod = cron["spec"]["jobTemplate"]["spec"]["template"]
    assert pod["metadata"]["labels"]["app.kubernetes.io/name"] == "workflow-schedule"
    spec = pod["spec"]
    assert spec["serviceAccountName"] == "workflow-schedule"
    assert spec["automountServiceAccountToken"] is False
    [container] = spec["containers"]
    refs = [e for e in container["env"] if "valueFrom" in e]
    assert refs == [{"name": "RUN_RECEIVER_TOKEN",
                     "valueFrom": {"secretKeyRef": {"name": "run-receiver-secret", "key": "RUN_RECEIVER_TOKEN"}}}]
    assert "envFrom" not in container
    assert [v for v in spec["volumes"] if "configMap" not in v] == []
    assert spec["volumes"][0]["configMap"]["name"] == "merge-check-schedule-script"
    # The deadline of the call covers the time limit of a run and the 60 s of the receiver.
    agent = yaml.safe_load((APP / "agents.yaml").read_text())["agents"]["merge-check"]["job"]["spec"]
    wait = int(next(e["value"] for e in container["env"] if e["name"] == "WAIT_SECONDS"))
    assert agent["activeDeadlineSeconds"] + 60 <= wait < cron["spec"]["jobTemplate"]["spec"]["activeDeadlineSeconds"]


def test_the_service_account_of_the_schedule_has_no_token_and_no_role():
    sa = one(APP / "rbac.yaml", "ServiceAccount", "workflow-schedule")
    assert sa["automountServiceAccountToken"] is False
    for binding in [d for d in docs(APP / "rbac.yaml") if d["kind"] in ("RoleBinding", "ClusterRoleBinding")]:
        assert all(s.get("name") != "workflow-schedule" for s in binding["subjects"]), binding["metadata"]["name"]


def test_the_schedule_reaches_the_run_receiver_only():
    policy = one(APP / "networkpolicy.yaml", "CiliumNetworkPolicy", "workflow-schedule")
    assert policy["spec"]["endpointSelector"] == {"matchLabels": {"app.kubernetes.io/name": "workflow-schedule"}}
    assert "ingress" not in policy["spec"]
    [rule] = policy["spec"]["egress"]
    [to] = rule["toEndpoints"]
    assert to["matchLabels"]["app.kubernetes.io/name"] == "run-receiver"
    assert rule["toPorts"] == [{"ports": [{"port": "8080", "protocol": "TCP"}]}]
    receiver = one(APP / "networkpolicy.yaml", "CiliumNetworkPolicy", "run-receiver")
    sources = [m["matchLabels"].get("app.kubernetes.io/name") for r in receiver["spec"]["ingress"]
               for m in r.get("fromEndpoints", [])]
    assert "workflow-schedule" in sources


def env_of(agent):
    job = yaml.safe_load((APP / "agents.yaml").read_text())["agents"][agent]["job"]
    [container] = job["spec"]["template"]["spec"]["containers"]
    return job, container, {e["name"]: e for e in container["env"]}


def test_the_job_template_sets_the_owner_decisions():
    job, container, env = env_of("merge-check")
    want = {
        "AGENT_NAME": "merge-check",
        "SANDBOX_PROVIDERS": "model-gateway,github-merge-check,seal-records",
        "AGENT_ENV_MERGE_CHECK_SEAL_URL": "http://write-guard.agents-infra.svc.cluster.local:8082/seals",
        "AGENT_ENV_MODEL_ID": "agents-workflows",
        "AGENT_ENV_MODEL_GATEWAY_URL": "http://litellm-app.ai.svc.cluster.local:4000",
        "AGENT_ENV_MERGE_CHECK_REPOSITORIES": "iT3E/tnwks-ops,iT3E/tnwks-agent-image,iT3E/github-workflows,iT3E/app-repo-template,iT3E/tnwks-model-bridge,iT3E/tnwks-workflow-agents,iT3E/tnwks-host-mcp,iT3E/tnwks-vault-mcp,iT3E/tnwks-diagram-mcp,iT3E/tnwks-calendar-mcp,iT3E/tnwks-sandbox-image,iT3E/tnwks-git-gate,iT3E/tnwks-mealie-mcp,iT3E/tnwks-ski-planner",
        "AGENT_ENV_MERGE_CHECK_AGENT_APPS": "tnwks-infra-agent[bot]",
        "AGENT_ENV_MERGE_CHECK_OWNER_ID": "26583558",
        "AGENT_ENV_MERGE_CHECK_APP_ID": "5740538",
        "AGENT_ENV_MERGE_CHECK_REVIEW_REPOSITORIES": "iT3E/tnwks-agent-image,iT3E/github-workflows,iT3E/app-repo-template,iT3E/tnwks-model-bridge,iT3E/tnwks-workflow-agents,iT3E/tnwks-host-mcp,iT3E/tnwks-vault-mcp,iT3E/tnwks-diagram-mcp,iT3E/tnwks-calendar-mcp,iT3E/tnwks-sandbox-image,iT3E/tnwks-git-gate,iT3E/tnwks-mealie-mcp",
        "AGENT_ENV_MERGE_CHECK_REVIEWER_LOGIN": "tnwks-renovate-reviewer[bot]",
    }
    assert {k: env[k].get("value") for k in want} == want
    assert IMAGE.fullmatch(container["image"])
    assert env["SANDBOX_IMAGE"]["value"] == container["image"]
    assert [v["configMap"]["name"] for v in job["spec"]["template"]["spec"]["volumes"] if "configMap" in v] == [
        "merge-check-policy"]
    # No name of a credential in a sandbox variable (the run job refuses one).
    names = [n[len("AGENT_ENV_"):] for n in env if n.startswith("AGENT_ENV_")]
    assert not [n for n in names if re.search("KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE", n)]


def test_the_privacy_terms_are_the_one_variable_from_a_secret():
    _, container, env = env_of("merge-check")
    # A variable of the run job, which sends the terms in the request body:
    # never a variable of the sandbox (AGENT_ENV_), which is on the command line.
    assert [n for n, e in env.items() if "valueFrom" in e] == ["PRIVACY_TERMS"]
    assert env["PRIVACY_TERMS"]["valueFrom"] == {
        "secretKeyRef": {"name": "write-guard-terms", "key": "PRIVACY_TERMS"}}
    assert "value" not in env["PRIVACY_TERMS"]
    assert not [n for n in env if "PRIVACY" in n and n != "PRIVACY_TERMS"]
    assert "envFrom" not in container
    text = ADMISSION.read_text()
    assert "e.valueFrom.secretKeyRef.name == 'write-guard-terms'" in text
    assert "e.valueFrom.secretKeyRef.key == 'PRIVACY_TERMS'" in text
    assert "e.name == 'PRIVACY_TERMS' && !has(e.value)" in text
    assert "!variables.env.exists(e, e.name == 'AGENT_ENV_PRIVACY_TERMS')" in text
    assert "e.name == 'AGENT_ENV_PRIVACY_TERMS' &&" not in text
    assert "variables.agent == 'merge-check'" in text
    _, _, reviewer = env_of("renovate-reviewer")
    assert not [n for n, e in reviewer.items() if "valueFrom" in e]


def test_each_agent_has_the_providers_of_the_admission_policy():
    text = ADMISSION.read_text()
    for agent in ("renovate-reviewer", "merge-check"):
        _, _, env = env_of(agent)
        assert f"'{agent}': '{env['SANDBOX_PROVIDERS']['value']}'" in text, agent


def test_each_image_of_the_workflow_agents_is_the_same_release():
    images = set()
    for path in APP.glob("*.yaml"):
        images |= set(IMAGE.findall(path.read_text()))
        assert "tnwks-workflow-agents:0.3" not in path.read_text(), path
    assert len(images) == 1, images


def test_the_image_has_the_provider_of_the_seal_records():
    # The image makes the provider seal-records from release 0.13.0 on.
    [version] = {m.split(":")[1].split("@")[0] for m in IMAGE.findall((APP / "providers.yaml").read_text())}
    assert tuple(int(n) for n in version.split(".")) >= (0, 13, 0), "needs the image with the provider seal-records"


def test_the_bearer_of_the_seal_records_is_in_the_providers_job_only():
    cron = one(APP / "providers.yaml", "CronJob", "workflow-providers")
    [container] = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
    [entry] = [e for e in container["env"] if e["name"] == "SEAL_RECORDS_KEY"]
    # Optional: without the Secret the job still renews the tokens.
    assert entry["valueFrom"] == {"secretKeyRef": {
        "name": "workflow-seal-read-token", "key": "SEAL_READ_TOKEN", "optional": True}}
    for path in APP.glob("*.yaml"):
        if path.name != "providers.yaml" and not path.name.endswith(".sops.yaml"):
            assert "workflow-seal-read-token" not in path.read_text(), path
    _, _, reviewer = env_of("renovate-reviewer")
    assert "seal-records" not in reviewer["SANDBOX_PROVIDERS"]["value"]
    profile = yaml.safe_load((APP / "providers/workflow-seal-records.yaml").read_text())
    assert profile["id"] == "workflow-seal-records"
    [credential] = profile["credentials"]
    assert credential["env_vars"] == ["SEAL_RECORDS_KEY"]
    [endpoint] = profile["endpoints"]
    _, _, env = env_of("merge-check")
    assert env["AGENT_ENV_MERGE_CHECK_SEAL_URL"]["value"] == f"http://{endpoint['host']}:{endpoint['port']}/seals"
    assert endpoint["enforcement"] == "enforce"
    assert endpoint["rules"] == [{"allow": {"method": "GET", "path": "/seals"}}]
    kustomization = (APP / "kustomization.yaml").read_text()
    assert "workflow-seal-records.yaml=./providers/workflow-seal-records.yaml" in kustomization
    assert "./secret-seal-read-token.sops.yaml" in kustomization


def test_the_providers_job_asks_for_the_list_of_the_merge_check():
    cron = one(APP / "providers.yaml", "CronJob", "workflow-providers")
    spec = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    [container] = spec["containers"]
    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["MERGE_CHECK_GITHUB_APP_ID"] == env["GITHUB_APP_ID"] == "5740538"
    assert env["MERGE_CHECK_GITHUB_REPOSITORY"] == "iT3E/tnwks-ops,iT3E/tnwks-agent-image,iT3E/github-workflows,iT3E/app-repo-template,iT3E/tnwks-model-bridge,iT3E/tnwks-workflow-agents,iT3E/tnwks-host-mcp,iT3E/tnwks-vault-mcp,iT3E/tnwks-diagram-mcp,iT3E/tnwks-calendar-mcp,iT3E/tnwks-sandbox-image,iT3E/tnwks-git-gate,iT3E/tnwks-mealie-mcp,iT3E/tnwks-ski-planner"
    assert env["MERGE_CHECK_GITHUB_APP_PERMISSIONS"] == (
        "checks:write,actions:read,contents:read,pull_requests:write,metadata:read")
    # The list of the reviewer stays as it was.
    assert env["GITHUB_APP_PERMISSIONS"] == "contents:read,pull_requests:write,checks:read"
    # The App holds Contents write for its approvals (design 0011 v1.3); no token asks for it.
    assert env["GITHUB_APP_HELD_PERMISSIONS"] == "contents:write"
    assert "contents:write" not in env["GITHUB_APP_PERMISSIONS"] + env["MERGE_CHECK_GITHUB_APP_PERMISSIONS"]
    # The same key file, from the one Secret that holds it, mounted here only.
    mounts = {m["mountPath"]: m["name"] for m in container["volumeMounts"]}
    assert env["MERGE_CHECK_GITHUB_APP_KEY_FILE"] == env["GITHUB_APP_KEY_FILE"] == "/github-app/private-key.pem"
    assert mounts["/github-app"] == "github-app"
    for path in APP.glob("*.yaml"):
        if path.name != "providers.yaml" and not path.name.endswith(".sops.yaml"):
            assert not re.search(r"key: GITHUB_APP_PRIVATE_KEY", path.read_text()), path


def test_the_profile_allows_the_calls_of_the_merge_check_on_its_repositories_only():
    profile = yaml.safe_load((APP / "providers/workflow-merge-check.yaml").read_text())
    assert profile["id"] == "workflow-merge-check"
    [endpoint] = profile["endpoints"]
    assert endpoint["host"] == "api.github.com"
    rules = [r["allow"] for r in endpoint["rules"]]
    repos = tuple(f"iT3E/{x}" for x in ("tnwks-ops", "tnwks-agent-image", "github-workflows", *NEW_REPOSITORIES,
                                       *GATE_ONLY_REPOSITORIES))
    assert all(any(r["path"] == f"/repos/{x}" or r["path"].startswith(f"/repos/{x}/") for x in repos) for r in rules)
    # The reviews of design 0011 v1.3: on the repositories of MERGE_CHECK_REVIEW_REPOSITORIES only.
    reviews = ("/pulls/*/reviews", "/pulls/*/reviews/*/dismissals")
    review_repos = repos[1:-len(GATE_ONLY_REPOSITORIES)]
    review_rules = [r for r in rules if any(r["path"].removeprefix(f"/repos/{x}") in reviews for x in review_repos)]
    assert review_rules == [
        {"method": m, "path": f"/repos/{x}{p}"}
        for x in review_repos
        for m, p in (("GET", "/pulls/*/reviews"), ("POST", "/pulls/*/reviews"), ("PUT", "/pulls/*/reviews/*/dismissals"))
    ]
    assert not [r for r in rules if r not in review_rules and "/reviews" in r["path"]]
    writes = [r for r in rules if r["method"] != "GET" and r not in review_rules]
    assert writes == [{"method": "POST", "path": f"/repos/{x}/check-runs"} for x in repos]
    ops = {r["path"].removeprefix("/repos/iT3E/tnwks-ops") for r in rules if r["path"].startswith("/repos/iT3E/tnwks-ops")}
    # The same calls, but the tarball, which only the class list proof of tnwks-ops reads.
    for x in repos[1:]:
        calls = {r["path"].removeprefix(f"/repos/{x}") for r in rules if r["path"] == f"/repos/{x}" or r["path"].startswith(f"/repos/{x}/")}
        assert calls - set(reviews) == ops - {"/tarball/*"}, x
    kustomization = (APP / "kustomization.yaml").read_text()
    assert "workflow-merge-check.yaml=./providers/workflow-merge-check.yaml" in kustomization
    assert "policy.yaml=./policies/merge-check.yaml" in kustomization
    assert "merge_check_schedule.py=./scripts/merge_check_schedule.py" in kustomization


def test_the_sandbox_policy_allows_the_tarball_with_no_credential():
    policy = yaml.safe_load((APP / "policies/merge-check.yaml").read_text())
    rules = policy["network_policies"]
    assert set(rules) == {"otel", "codeload"}
    [endpoint] = rules["codeload"]["endpoints"]
    assert endpoint["host"] == "codeload.github.com" and endpoint["port"] == 443
    assert [r["allow"] for r in endpoint["rules"]] == [{"method": "GET", "path": "/iT3E/tnwks-ops/legacy.tar.gz/**"}]
    assert "/app" in policy["filesystem_policy"]["read_only"]


def git_files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return set(out.splitlines())


def matches(pattern, path):
    """The path patterns of the tier file (src/agents/merge_check/tiers.py of the workflow agents)."""
    anywhere = pattern.startswith("**/")
    body = pattern[3:] if anywhere else pattern
    folder = body.endswith("/")
    parts = ["[^/]*".join(re.escape(x) for x in p.split("*")) for p in body.rstrip("/").split("/")]
    regex = ("(?:.*/)?" if anywhere else "") + "/".join(parts) + ("/.*" if folder else "")
    return re.fullmatch(regex, path) is not None


def test_the_tier_file_names_files_of_this_branch():
    tiers = tomllib.loads((ROOT / ".github/merge-tiers.toml").read_text())
    assert set(tiers) <= {"hard", "exceptions", "build_success_workflow", "sealed"}
    files = git_files() | {".github/merge-tiers.toml"}
    # The proof of a sealed file (effort 0012) trusts this list, so the list is a hard path.
    assert tiers["sealed"] == {"targets": "kubernetes/apps/ai/agents/infra/agent/config/seal-targets.yaml"}
    assert tiers["sealed"]["targets"] in files
    assert any(matches(p, tiers["sealed"]["targets"]) for p in tiers["hard"]["paths"])
    for pattern in tiers["hard"]["paths"]:
        assert any(matches(pattern, f) for f in files), pattern
    for block in tiers["hard"]["blocks"]:
        lines = [x.strip() for x in (ROOT / block["path"]).read_text().splitlines()]
        assert lines.count(block["begin"]) == 1 and lines.count(block["end"]) == 1, block
        assert lines.index(block["begin"]) < lines.index(block["end"]), block
    assert set(tiers["hard"]["content"]["rules"]) <= {"sops", "link_or_submodule", "path_out_of_folder", "unparsed_yaml"}
    for exception in tiers["exceptions"]:
        assert any(matches(exception["path"], f) for f in files), exception
        if exception["proof"] == "classlist":
            assert exception["script"] in files


def test_the_controls_are_hard_and_the_rest_goes_to_the_model():
    """The list of the owner of 2026-12-30: what decides a merge, what an agent
    may do, and who gets into GitHub and AWS stay with him."""
    patterns = tomllib.loads((ROOT / ".github/merge-tiers.toml").read_text())["hard"]["paths"]
    agents = "kubernetes/apps/ai/agents/"
    for path in (
        ".github/workflows/new.yaml",
        ".github/scripts/owner-label-check.py",
        ".github/merge-tiers.toml",
        ".github/renovate/autoMerge.json5",
        ".github/renovate/groups.json5",
        ".github/flate/supply.sh",
        agents + "workflows/kustomization.yaml",
        agents + "workflows/namespace.yaml",
        agents + "workflows/sandbox-gateway/ks.yaml",
        "kubernetes/apps/flux-system/admission/app/infra-flux-mcp.yaml",
        "kubernetes/apps/flux-system/admission/app/kustomization.yaml",
        "kubernetes/apps/flux-system/admission/ks.yaml",
        agents + "workflows/run-receiver/app/agents.yaml",
        agents + "workflows/run-receiver/admission/admissionpolicy.yaml",
        agents + "infra/write-guard/app/guard.py",
        agents + "infra/agent/config/openclaw.json",
        agents + "infra/agent/config/policy.jsonc",
        agents + "household/agent/config/sandbox-policy.yaml",
        "kubernetes/apps/ai/mcp-gateway/app/config/config.yaml",
        "infrastructure/terraform/environments/prod/github/main.tf",
    ):
        assert any(matches(p, path) for p in patterns), path
    for path in (
        ".github/labels.yaml",
        "AGENTS.md",
        agents + "infra/agent/config/read-guidance.md",
        agents + "monitoring/app/prometheusrule.yaml",
        "kubernetes/apps/flux-system/admission/app/policy.yaml",
    ):
        assert not any(matches(p, path) for p in patterns), path


def test_each_file_of_an_agent_config_is_hard_or_a_text():
    """The patterns name file types, so a new type or a subfolder must not drop out in silence."""
    patterns = tomllib.loads((ROOT / ".github/merge-tiers.toml").read_text())["hard"]["paths"]
    files = [f for f in git_files() if re.match(r"kubernetes/apps/ai/agents/[^/]+/agent/config/", f)]
    assert files
    for f in files:
        assert f.endswith(".md") or any(matches(p, f) for p in patterns), f


def test_the_identity_module_and_the_bootstrap_roots_are_hard():
    """Effort 0012, phase 4: each file of the module that holds the SOPS key
    and its roles, and of the bootstrap roots, goes to the owner."""
    patterns = tomllib.loads((ROOT / ".github/merge-tiers.toml").read_text())["hard"]["paths"]
    terraform = "infrastructure/terraform/"
    for folder in (terraform + "modules/aws/identity/", terraform + "environments/bootstrap/"):
        assert folder in patterns
        files = [f for f in git_files() if f.startswith(folder)]
        assert files, folder
        for f in [*files, folder + "new.tf", folder + "new/main.tf"]:
            assert any(matches(p, f) for p in patterns), f
    # A neighbor of the module does not match.
    assert not any(matches(p, terraform + "modules/aws/identity.tf") for p in patterns)


def test_the_model_route_of_the_merge_check_is_in_a_marked_block():
    text = (ROOT / "kubernetes/apps/ai/litellm/app/configmap.yaml").read_text()
    name = text.split("# BEGIN merge-check model name", 1)[1].split("# END merge-check model name", 1)[0]
    assert name.strip() == "agents-workflows: claude-opus-bridge-workflows"
    entry = text.split("# BEGIN merge-check model entry", 1)[1].split("# END merge-check model entry", 1)[0]
    assert "model_name: claude-opus-bridge-workflows" in entry
    assert "bedrock" not in entry.lower()


def test_the_secret_of_the_terms_is_a_byte_copy_of_the_write_guard_file():
    """bin/privacy-terms copies the SOPS file of the write guard to the run
    receiver byte for byte: a change of the terms that misses one fails here."""
    guard = ROOT / "kubernetes/apps/ai/agents/infra/write-guard/app/secret.sops.yaml"
    copy = APP / "secret-merge-check.sops.yaml"
    assert copy.read_bytes() == guard.read_bytes()
    doc = yaml.safe_load(copy.read_text())
    # The sops MAC covers the name, so the copy keeps it; the Kustomization
    # gives it the namespace agents-workflows.
    assert doc["kind"] == "Secret"
    assert doc["metadata"] == {"name": "write-guard-terms"}
    assert doc["stringData"]["PRIVACY_TERMS"].startswith("ENC[AES256_GCM,")
    assert "./secret-merge-check.sops.yaml" in yaml.safe_load((APP / "kustomization.yaml").read_text())["resources"]
    _, _, env = env_of("merge-check")
    assert env["PRIVACY_TERMS"]["valueFrom"]["secretKeyRef"] == {"name": "write-guard-terms", "key": "PRIVACY_TERMS"}
