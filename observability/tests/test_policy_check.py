"""The policy check of the household and infra agent pods (Design Doc of
effort 0007 in tnwks-coe, sections 4.1.3 and 4.2.7, task 3.3 of its plan).

- policy.jsonc of each domain has the rules of section 4.2.7: the allow list
  (`tools.alsoAllow.expected`) and the deny list (`tools.denyTools`) of each
  agent, `sandbox.requireMode` and `sandbox.allowBackends`,
  `tools.fs.requireWorkspaceOnly` on finance and health, and
  `tools.exec.allowHosts` and `tools.elevated.allow`. Its lists are the lists
  of the config (test_household_agent.py, test_infra_read_servers.py), and its
  hash is `plugins.entries.policy.config.expectedHash` of the config.
- The Component kubernetes/components/agent-policy-check puts the init
  container second in the pod, on the image of the gateway, with the config
  and no secret.
- In the agent image, policy-check.sh passes on the household config and
  stops the start on each planted break: a rule of the config that breaks a
  control, a policy file that is not the reviewed one, and no hash.

The household files are its config in git
(kubernetes/apps/ai/agents/household/agent/config/). Until the infra config
is in git, its files come from infra-fixture/. The container test needs
Docker: without it the test is skipped, except in CI, where it fails.
"""

import copy
import functools
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import test_household_agent as household
import test_infra_read_servers as infra
import yaml
from test_agent_rollout import kustomize
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
COMPONENT = ROOT / "kubernetes/components/agent-policy-check"
SCRIPT = COMPONENT / "policy-check.sh"
HOUSEHOLD_DIR = household.CONFIG_DIR
INFRA_POLICY = infra.CONFIG.parent / "policy.jsonc"
POLICY_PATH = "/home/node/config/policy.jsonc"
# The agent image: the image of the household pod, the one the Component
# takes from the container `agent` (render()).


def parse_jsonc(text: str) -> dict:
    """policy.jsonc with comment lines (the form these files keep: no comment
    after a value, no trailing comma)."""
    return json.loads("\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//")))


def policy_hash(policy: dict) -> str:
    """The hash of OpenClaw 2026.11.12 (extensions/policy/src/
    policy-state-attestation.ts): SHA-256 of the JSON with its keys sorted."""
    text = json.dumps(policy, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def household_policy() -> dict:
    return parse_jsonc((HOUSEHOLD_DIR / "policy.jsonc").read_text())


def test_the_household_policy_has_the_rules_of_the_design():
    p = household_policy()
    assert set(p) == {"sandbox", "tools", "scopes"}
    assert p["sandbox"] == {"requireMode": ["all"], "allowBackends": ["openshell"]}
    assert p["tools"] == {"exec": {"allowHosts": ["sandbox"]}, "elevated": {"allow": False}}
    assert set(p["scopes"]) == set(household.IDS)
    for i in household.IDS:
        scope = p["scopes"][i]
        assert scope["agentIds"] == [i]
        assert set(scope) == {"agentIds", "tools"}
        tools = scope["tools"]
        assert tools["alsoAllow"] == {"expected": household.ALLOW[i]}, i
        assert tools["denyTools"] == household.DENY[i], i
        assert tools.get("fs") == ({"requireWorkspaceOnly": True} if i != "coordinator" else None), i


def test_the_household_config_names_the_policy_file_and_its_hash():
    c = json.loads((HOUSEHOLD_DIR / "openclaw.json").read_text())
    assert "policy" in c["plugins"]["allow"]
    assert c["plugins"]["entries"]["policy"] == {"enabled": True, "config": {
        "enabled": True, "path": POLICY_PATH, "expectedHash": policy_hash(household_policy())}}


def test_the_infra_policy_has_the_rules_of_the_design():
    if not INFRA_POLICY.exists():
        pytest.fail(f"{INFRA_POLICY.relative_to(ROOT)} is not there")
    p = parse_jsonc(INFRA_POLICY.read_text())
    c = json.loads(infra.CONFIG.read_text())
    (entry,) = c["agents"]["entries"].values()
    assert p["sandbox"] == {"requireMode": ["all"], "allowBackends": ["openshell"]}
    assert p["tools"]["exec"] == {"allowHosts": ["sandbox"]} and p["tools"]["elevated"] == {"allow": False}
    (scope,) = p["scopes"].values()
    assert scope["agentIds"] == ["infra"]
    assert scope["tools"]["alsoAllow"] == {"expected": entry["tools"]["alsoAllow"]}
    assert set(infra.WEB) <= set(scope["tools"]["denyTools"])
    assert c["plugins"]["entries"]["policy"] == {"enabled": True, "config": {
        "enabled": True, "path": POLICY_PATH, "expectedHash": policy_hash(p)}}


def test_the_hash_is_the_hash_of_openclaw():
    """stableJson of OpenClaw: the keys sorted at each level, no spaces, the
    order of a list kept. The container tests check the value itself: a hash
    that OpenClaw computes another way fails the pass test."""
    assert policy_hash({"tools": {"elevated": {"allow": False}}}) == policy_hash(
        json.loads('{ "tools" : { "elevated" : { "allow" : false } } }'))
    assert policy_hash({"b": 1, "a": [2, {"d": 3, "c": "x"}]}) == \
        "sha256:" + hashlib.sha256(b'{"a":[2,{"c":"x","d":3}],"b":1}').hexdigest()


# The Component.


@functools.cache
def render() -> dict:
    """The Deployment of the household agent, with the Component that its
    kustomization.yaml names: a pod with the values check first and a
    container `agent`."""
    app = AGENTS / "household/agent/app"
    out = subprocess.run([*kustomize(), "--load-restrictor", "LoadRestrictionsNone", str(app)],
                         capture_output=True, text=True, timeout=120, check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    (deployment,) = [d for d in yaml.safe_load_all(out.stdout)
                     if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "agent"]
    return deployment


def test_the_component_puts_the_check_second_on_the_gateway_image():
    pod = render()["spec"]["template"]["spec"]
    names = [c["name"] for c in pod["initContainers"]]
    assert names[:2] == ["values-check", "policy-check"]
    (check,) = [c for c in pod["initContainers"] if c["name"] == "policy-check"]
    (agent,) = [c for c in pod["containers"] if c["name"] == "agent"]
    assert check["image"] == agent["image"]
    assert check["command"] == ["sh", "/policy-check/policy-check.sh"]
    # The config and the script, read only, and a scratch directory: no
    # state, no secret and no network of its own.
    assert check["volumeMounts"] == [
        {"name": "config", "mountPath": "/home/node/config", "readOnly": True},
        {"name": "policy-check", "mountPath": "/policy-check", "readOnly": True},
        {"name": "policy-check-tmp", "mountPath": "/tmp", "subPath": "tmp"},
    ]
    # The first container makes that directory, private to the user of the pod.
    values = pod["initContainers"][0]
    assert {"name": "policy-check-tmp", "mountPath": "/scratch"} in values["volumeMounts"]
    script = values["command"][2].splitlines()
    assert script[:3] == ["set -eu", "mkdir -p /scratch/tmp", "chmod 0700 /scratch/tmp"]
    assert "envFrom" not in check and "secret" not in json.dumps(check["env"]).lower()
    assert check["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"]}}
    volumes = {v["name"]: v for v in pod["volumes"]}
    assert volumes["policy-check"]["configMap"]["name"].startswith("agent-policy-check-")
    assert volumes["policy-check-tmp"] == {"name": "policy-check-tmp", "emptyDir": {"sizeLimit": "64Mi"}}


def test_no_kustomization_takes_the_component_before_its_pods_exist():
    """Inert until the household and infra workstreams take it: each user is
    the app of one of those two domains."""
    for path in (ROOT / "kubernetes").rglob("kustomization.yaml"):
        k = yaml.safe_load(path.read_text()) or {}
        for entry in k.get("components") or []:
            if (path.parent / entry).resolve() == COMPONENT:
                assert path.parent.relative_to(AGENTS).parts[0] in ("household", "infra"), path


# The script in the agent image.


@functools.cache
def check_key() -> str:
    """The config path of the rendered policy-check of household: the port key
    openclaw-port.json since phase 6 (effort 0017, the patch in
    household/agent/app/kustomization.yaml)."""
    pod = render()["spec"]["template"]["spec"]
    (check,) = [c for c in pod["initContainers"] if c["name"] == "policy-check"]
    (path,) = [e["value"] for e in check["env"] if e["name"] == "OPENCLAW_CONFIG_PATH"]
    return path


def check_tmp(check: dict) -> str:
    """/tmp with the mode that it has in the pod. The root of an emptyDir is
    writable by all and has no sticky bit, and OpenClaw 2026.12.21 refuses
    such a directory once its state directory is not empty. A subPath is the
    private directory that values-check makes."""
    (mount,) = [m for m in check["volumeMounts"] if m["mountPath"] == "/tmp"]
    return "/tmp:mode=0700,uid=1000,gid=1000" if mount.get("subPath") else "/tmp:mode=0777"


def run_check(config: dict | None = None, policy_text: str | None = None) -> tuple[int, str]:
    tmp = scratch()
    (tmp / Path(check_key()).name).write_text(
        json.dumps(config if config is not None else household_config()))
    (tmp / "policy.jsonc").write_text(policy_text if policy_text is not None
                                      else (HOUSEHOLD_DIR / "policy.jsonc").read_text())
    (tmp / "telegram-groups.json").write_text('{"-1000000000001": {"requireMention": false}}')
    # The admin grant of the UI that openclaw.json includes (the Secret of
    # the owner in the pod, docs/apps/browserless.md).
    (tmp / "identity-scopes.json").write_text(json.dumps({"adult1@example.invalid": ["operator.admin"]}))
    for path in tmp.iterdir():
        path.chmod(0o644)
    scripts = scratch()
    (scripts / "policy-check.sh").write_text(SCRIPT.read_text())
    (scripts / "policy-check.sh").chmod(0o644)
    pod = render()["spec"]["template"]["spec"]
    (check,) = [c for c in pod["initContainers"] if c["name"] == "policy-check"]
    args = [docker(), "run", "--rm", "--quiet", "--network", "none", "--read-only", "--user", "1000:1000",
            "-v", f"{tmp}:/home/node/config:ro", "-v", f"{scripts}:/policy-check:ro",
            "--tmpfs", check_tmp(check)]
    for e in check["env"]:
        args += ["-e", f"{e['name']}={e['value']}"]
    result = subprocess.run([*args, "--entrypoint", "sh", check["image"], "/policy-check/policy-check.sh"],
                            capture_output=True, text=True, timeout=300, check=False)
    return result.returncode, (result.stdout + result.stderr).strip()


def household_config() -> dict:
    # The file that the policy-check of the pod reads (check_key).
    return json.loads((HOUSEHOLD_DIR / Path(check_key()).name).read_text())


def test_the_check_passes_on_the_household_config():
    assert run_check() == (0, "policy-check result=ok agents=3")


# The first run of the loop stops at a finding of any agent.
FINDING = "policy-check result=failed reason=policy agent=coordinator findings={} exit=1"

BREAKS = [
    ("finance may send", lambda c: c["agents"]["entries"]["finance"]["tools"]["deny"].remove("sessions_send"),
     FINDING.format("policy/tools-required-deny-missing")),
    ("a finance tool on the coordinator",
     lambda c: c["agents"]["entries"]["coordinator"]["tools"]["alsoAllow"].append("fin_vault__*"),
     FINDING.format("policy/tools-also-allow-unexpected")),
    ("no sandbox on health", lambda c: c["agents"]["entries"]["health"].__setitem__("sandbox", {"mode": "off"}),
     FINDING.format("policy/sandbox-mode-unapproved")),
    ("exec on the gateway host", lambda c: c["tools"]["exec"].__setitem__("host", "gateway"),
     FINDING.format("policy/tools-exec-host-unapproved")),
    ("finance files outside its workspace", lambda c: c["agents"]["entries"]["finance"]["tools"].pop("fs"),
     FINDING.format("policy/tools-fs-workspace-only-required")),
    ("no hash of the policy", lambda c: c["plugins"]["entries"]["policy"]["config"].pop("expectedHash"),
     "policy-check result=failed reason=no-policy"),
]


@pytest.mark.parametrize(("name", "change", "line"), BREAKS, ids=[b[0] for b in BREAKS])
def test_the_check_stops_the_start_on_a_planted_break(name, change, line):
    c = copy.deepcopy(household_config())
    change(c)
    assert run_check(config=c) == (1, line)


def test_the_check_stops_the_start_on_a_policy_file_that_is_not_the_reviewed_one():
    """A rule taken out of policy.jsonc changes its hash."""
    text = (HOUSEHOLD_DIR / "policy.jsonc").read_text().replace('"elevated": {"allow": false}', '"elevated": {}')
    assert text != (HOUSEHOLD_DIR / "policy.jsonc").read_text()
    assert run_check(policy_text=text) == (
        1, FINDING.format("policy/policy-hash-mismatch"))


# The explain step of the script (explain_agent) on a stand-in for the CLI:
# no Docker. The stand-in answers each call with the next outcome: a number
# is the exit code of a failed command, "good" or "bad" an answer of exit 0.
GOOD = {"agentId": "coordinator", "sandbox": {"mode": "all", "backend": "openshell", "sessionIsSandboxed": True},
        "elevated": {"enabled": False}}


def explain_with(tmp_path, outcomes):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    (function,) = re.findall(r"(?ms)^explain_agent\(\) \{.*?^\}$", SCRIPT.read_text())
    bad = dict(GOOD, sandbox=dict(GOOD["sandbox"], mode="off"))
    answers = {"good": json.dumps(GOOD), "bad": json.dumps(bad)}
    calls = tmp_path / "calls"
    program = "\n".join([
        f"OUT={tmp_path}",
        f"outcomes='{' '.join(map(str, outcomes))}'",
        'fail() { echo "policy-check result=failed $*"; exit 1; }',
        f'sleep() {{ echo "sleep $1" >> {tmp_path / "pauses"}; }}',
        "oc() {",
        f"  echo x >> {calls}",
        f"  n=$(wc -l < {calls})",
        '  o=$(echo $outcomes | cut -d " " -f "$n")',
        *[f"  if [ \"$o\" = {k} ]; then echo '{v}'; return 0; fi" for k, v in answers.items()],
        '  return "$o"',
        "}",
        function,
        'explain_agent coordinator && echo passed',
    ])
    out = subprocess.run(["sh", "-c", program], capture_output=True, text=True, timeout=60, check=False)
    pauses = (tmp_path / "pauses").read_text().split("\n")[:-1] if (tmp_path / "pauses").exists() else []
    return out.stdout.strip(), len(calls.read_text().splitlines()), pauses


def test_explain_passes_on_a_good_answer_with_one_call(tmp_path):
    assert explain_with(tmp_path, ["good"]) == ("passed", 1, [])


def test_a_failed_explain_command_is_tried_once_more(tmp_path):
    assert explain_with(tmp_path, [1, "good"]) == ("passed", 2, ["sleep 5"])


def test_the_time_out_of_explain_is_a_failed_command_too(tmp_path):
    assert explain_with(tmp_path, [124, "good"]) == ("passed", 2, ["sleep 5"])


def test_two_failed_explain_commands_fail_closed_with_the_exit_code(tmp_path):
    assert explain_with(tmp_path, [1, 124, "good"]) == (
        "policy-check result=failed reason=explain agent=coordinator exit=124", 2, ["sleep 5"])


def test_an_answer_that_fails_the_check_is_not_tried_again(tmp_path):
    """A good command whose answer is not the expected sandbox fails at once:
    the second try is for a failed command only."""
    assert explain_with(tmp_path, ["bad", "good"]) == (
        "policy-check result=failed reason=sandbox agent=coordinator", 1, [])


# The policy step of the script (policy_run and policy_agent) on a stand-in
# for the CLI, the form of the explain tests above: no Docker. The stand-in
# answers each call with the next outcome: "good" (ok, exit 0), "finding" (a
# finding of a rule, exit 1), "error" (an error of the CLI, exit 1), or a
# number, the exit code of a command with no answer that can be read.
POLICY_ANSWERS = {
    "good": ('{"ok": true, "findings": []}', 0),
    "finding": ('{"ok": false, "findings": [{"checkId": "policy/tools-required-deny-missing"}]}', 1),
    "error": ('{"ok": false, "error": {"type": "cli_error"}}', 1),
}


def policy_with(tmp_path, outcomes):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    text = SCRIPT.read_text()
    functions = [re.findall(rf"(?ms)^{name}\(\) \{{.*?^\}}$", text)[0] for name in ("policy_run", "policy_agent")]
    calls = tmp_path / "calls"
    program = "\n".join([
        f"OUT={tmp_path}",
        f"outcomes='{' '.join(map(str, outcomes))}'",
        'fail() { echo "policy-check result=failed $*"; exit 1; }',
        f'sleep() {{ echo "sleep $1" >> {tmp_path / "pauses"}; }}',
        "oc() {",
        f"  echo x >> {calls}",
        f"  n=$(wc -l < {calls})",
        '  o=$(echo $outcomes | cut -d " " -f "$n")',
        *[f"  if [ \"$o\" = {k} ]; then echo '{v}'; return {c}; fi" for k, (v, c) in POLICY_ANSWERS.items()],
        '  return "$o"',
        "}",
        *functions,
        'policy_agent coordinator && echo passed',
    ])
    out = subprocess.run(["sh", "-c", program], capture_output=True, text=True, timeout=60, check=False)
    pauses = (tmp_path / "pauses").read_text().split("\n")[:-1] if (tmp_path / "pauses").exists() else []
    return out.stdout.strip(), len(calls.read_text().splitlines()), pauses


def test_the_policy_step_passes_with_one_call(tmp_path):
    assert policy_with(tmp_path, ["good"]) == ("passed", 1, [])


def test_a_failed_policy_command_is_tried_once_more(tmp_path):
    """An error of the CLI (the form seen once in CI: error/cli_error, exit 1)
    is tried again after 5 seconds, as the explain step does."""
    assert policy_with(tmp_path, ["error", "good"]) == ("passed", 2, ["sleep 5"])


def test_an_unreadable_answer_or_a_time_out_is_a_failed_command_too(tmp_path):
    assert policy_with(tmp_path, [124, "good"]) == ("passed", 2, ["sleep 5"])


def test_two_failed_policy_commands_fail_closed(tmp_path):
    assert policy_with(tmp_path, ["error", "error", "good"]) == (
        "policy-check result=failed reason=policy agent=coordinator findings=error/cli_error exit=1", 2, ["sleep 5"])
    (tmp_path / "calls").unlink()
    (tmp_path / "pauses").unlink()
    assert policy_with(tmp_path, [1, 124, "good"]) == (
        "policy-check result=failed reason=policy agent=coordinator exit=124", 2, ["sleep 5"])


def test_a_finding_of_a_rule_is_not_tried_again(tmp_path):
    """A finding fails at once: the second try is for a failed command only."""
    line = ("policy-check result=failed reason=policy agent=coordinator"
            " findings=policy/tools-required-deny-missing exit=1")
    assert policy_with(tmp_path, ["finding", "good"]) == (line, 1, [])
