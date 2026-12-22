"""The jobs of each agent and the session check of the household (Design Doc
of effort 0007 in tnwks-coe, sections 4.2.1 and 4.2.7, controls 2, 3, 4 and
13): automations-sync.sh with an `agentId` on a job and homes.json in the
config.

The container tests start the household gateway of the agent image on the
household config, with a model profile in each agent's own store (the
auth-keys step of the design, with the gateway offline), on an internal
network. The sync script runs next to it as in the pod. The household
gateway takes its operators from a proxy (trusted-proxy), so the script
reaches the RPC on loopback with the password of the gateway, and a scratch
state for the device identity of its CLI. After the first pass, each test
changes the live sessions or the files, then runs one check by hand in the
sync container (`automations-sync.sh session-check`), so the check reads the
change and no earlier state.

The config is the household config in git
(kubernetes/apps/ai/agents/household/agent/config/). The finance lab (test_agent_automations.py) holds
that a config with no homes.json and jobs with no agentId run as before.
Docker is needed: without it a test is skipped, except in CI, where it fails.
"""

import json
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest
import test_household_agent as household
import yaml
from test_agent_automations import add_retrying, message, run
from test_hand_written_rules import docker, scratch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "kubernetes/apps/ai/agents/shared/scripts/automations-sync.sh"
CONFIG_DIR = household.CONFIG_DIR
VECTOR = ROOT / "kubernetes/apps/monitoring/vector/aggregator/config/vector.yaml"
# The image that the household runs, not the fixed image of the finance lab:
# what a gateway call returns to the check depends on the OpenClaw release.
(HOUSEHOLD,) = [d for d in yaml.safe_load_all(
    (ROOT / "kubernetes/apps/ai/agents/household/agent/app/deployment.yaml").read_text()) if d]
(IMAGE,) = [c["image"] for c in HOUSEHOLD["spec"]["template"]["spec"]["containers"] if c["name"] == "automations-sync"]

# The gateway password of the lab: a new value for each run.
PASSWORD = uuid.uuid4().hex
CHAT = "111111111"
# A direct chat of an adult with finance, not its Home (dmScope per-peer
# with the identity links of the adults).
DIRECT = "agent:finance:direct:adult1"
JOBS = [
    {"key": "monthly-close", "cron": "0 8 1 * *", "message": message("monthly-close"), "enabled": True,
     "agentId": "finance"},
    {"key": "checkup-reminder", "cron": "0 9 * * 1", "message": message("checkup-reminder"), "enabled": True,
     "agentId": "health"},
]
# The env of the household gateway: a test value for each name of the config.
ENV_NAMES = sorted(set(re.findall(r"\$\{([A-Z0-9_]+)\}", (CONFIG_DIR / "openclaw.json").read_text())))


def env_value(name: str) -> str:
    if name.endswith("CIDR"):
        return "10.0.0.0/8"
    if name.endswith("ORIGIN"):
        return "https://ui.example.test"
    return "test"


class Lab:
    def __init__(self, tool: str, work: Path, names: dict):
        self.tool, self.work, self.names = tool, work, names

    def call(self, method: str, params: dict) -> dict:
        out = run([self.tool, "exec", self.names["gateway"], "node", "/app/openclaw.mjs", "gateway", "call",
                   method, "--params", json.dumps(params), "--json"])
        return json.loads(out.stdout)

    def jobs(self) -> dict:
        out = run([self.tool, "exec", self.names["gateway"], "node", "/app/openclaw.mjs", "automations", "list",
                   "--all", "--json"])
        return {(j.get("agentId"), j.get("declarationKey")): j for j in json.loads(out.stdout)["jobs"]}

    def sessions(self, agent: str) -> dict:
        return {s["key"]: s for s in self.call("sessions.list", {"agentId": agent, "archived": "all"})["sessions"]}

    def log(self) -> list[str]:
        result = run([self.tool, "logs", self.names["sync"]])
        return (result.stdout + result.stderr).splitlines()

    def checks(self) -> list[str]:
        return [line for line in self.log() if line.startswith("session-check ")]

    def refused(self) -> str:
        """The calls that the gateway refused, from its log: the sync script
        keeps the text of an error out of its own log."""
        result = run([self.tool, "logs", self.names["gateway"]])
        lines = (result.stdout + result.stderr).splitlines()
        return "\n".join(line[:600] for line in lines if "res ✗" in line or "cron.add" in line)[-4000:]

    def write(self, name: str, text: str) -> None:
        path = self.work / "config" / name
        path.write_text(text)
        path.chmod(0o644)

    def check(self, config: str = "openclaw.json") -> str:
        """One session check now, in the sync container, as by hand: the
        script with the argument session-check. Its exit code is 0 on ok.
        The config is the file that the check takes as git."""
        out = run([self.tool, "exec", "-e", f"OPENCLAW_CONFIG_PATH=/home/node/config/{config}", self.names["sync"],
                   "sh", "/scripts/automations-sync.sh", "session-check"], check=False)
        (line,) = out.stdout.splitlines()
        assert out.returncode == (0 if line.startswith("session-check result=ok") else 1), out
        return line


@pytest.fixture(scope="module")
def lab():
    tool = docker()
    work = scratch()
    for sub in ("config", "scripts"):
        (work / sub).mkdir()
        (work / sub).chmod(0o755)
    for path in CONFIG_DIR.iterdir():
        shutil.copy(path, work / "config" / path.name)
    # The config without its database key, the household before phase 6
    # (effort 0017): the lab has no database cluster.
    config = json.loads((CONFIG_DIR / "openclaw.json").read_text())
    config.pop("database", None)
    (work / "config/openclaw.json").write_text(json.dumps(config, indent=2))
    # The admin grant of the UI that openclaw.json includes (the Secret of
    # the owner in the pod, docs/apps/browserless.md).
    (work / "config/identity-scopes.json").write_text(json.dumps({"adult1@example.invalid": ["operator.admin"]}))
    (work / "config/telegram-groups.json").write_text("{}")
    (work / "config/automations.json").write_text(json.dumps({"jobs": JOBS}))
    shutil.copy(SCRIPT, work / "scripts/automations-sync.sh")
    for path in work.rglob("*"):
        if path.is_file():
            path.chmod(0o644)
    (work / "data").mkdir()
    (work / "data").chmod(0o1777)
    tag = uuid.uuid4().hex[:8]
    net = f"session-check-{tag}"
    names = {n: f"session-check-{n}-{tag}" for n in ("gateway", "sync")}
    env = ["-e", "OPENCLAW_CONFIG_PATH=/home/node/config/openclaw.json", "-e", "OPENCLAW_CONFIG_READONLY=1",
           "-e", "OPENCLAW_NO_AUTO_UPDATE=1", "-e", "DO_NOT_TRACK=1", "-e", "OPENCLAW_OFFLINE=1",
           "-e", f"OPENCLAW_GATEWAY_PASSWORD={PASSWORD}"]
    state = ["-e", "OPENCLAW_STATE_DIR=/home/node/data/state", "-e", "XDG_CACHE_HOME=/home/node/data/state/.cache",
             "--tmpfs", "/home/node/.config:uid=1000,gid=1000", "-v", f"{work}/data:/home/node/data"]
    base = ["--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp:uid=1000,gid=1000",
            "-v", f"{work}/config:/home/node/config:ro"]
    try:
        run([tool, "network", "create", "--internal", net])
        # One profile for each agent in its own store, and its order, with
        # the gateway offline (the auth-keys step of section 4.2.2).
        # The paste exits 1 with a read-only config, and saves the key. A
        # process of the step can leave the offline ownership of the state
        # behind (OBS-346 of the design), and a paste or an order step then
        # fails. So each try runs the three steps in turn: recover a stale
        # lease (recover-lock, then its confirm), paste the key, set the
        # order; up to 10 tries for each agent. A last recover at the end
        # lets the gateway start at once. On a final failure the step prints
        # the last lines of the paste and of the order step (lab test keys
        # only), so the log shows the error.
        recover = ("fp=$(node /app/openclaw.mjs gateway recover-lock --json 2>/dev/null | node -e 'let s=\"\";"
                   "process.stdin.on(\"data\",d=>s+=d).on(\"end\",()=>{try{const j=JSON.parse(s.slice(s.indexOf(\"{\")));"
                   "console.log(j.present?j.confirmation||\"\":\"\")}catch{console.log(\"\")}})'); [ -z \"$fp\" ] || "
                   "node /app/openclaw.mjs gateway recover-lock --confirm \"$fp\" --json >/dev/null 2>&1; ")
        keys = "".join(f"ok=; for t in 1 2 3 4 5 6 7 8 9 10; do {recover}"
                       f"printf %s test-key-{i} | node /app/openclaw.mjs models auth paste-api-key --provider litellm"
                       f" --agent {i} --profile-id litellm:{i} > /tmp/paste.out 2>&1;"
                       f" node /app/openclaw.mjs models auth order set --provider litellm --agent {i} litellm:{i}"
                       f" > /tmp/order.out 2>&1 && ok=1 && break; sleep 3; done;"
                       f" [ -n \"$ok\" ] || {{ echo \"keys: order of {i} failed after 10 tries\" >&2;"
                       f" echo \"keys: last paste:\" >&2; tail -n 5 /tmp/paste.out >&2;"
                       f" echo \"keys: last order:\" >&2; tail -n 5 /tmp/order.out >&2; exit 1; }}; "
                       for i in household.IDS)
        keys += recover + "true"
        run([tool, "run", "--rm", "--network", net, *base, *env, *state, "--entrypoint", "sh", IMAGE, "-c", keys])
        run([tool, "run", "-d", "--quiet", "--name", names["gateway"], "--network", net, *base, *env, *state,
             *[a for n in ENV_NAMES for a in ("-e", f"{n}={env_value(n)}")],
             IMAGE])
        lab = Lab(tool, work, names)
        deadline = time.monotonic() + 300
        while run([tool, "exec", names["gateway"], "node", "/app/openclaw.mjs", "automations", "status"],
                  check=False).returncode != 0:
            assert time.monotonic() < deadline, run([tool, "logs", names["gateway"]], check=False).stderr[-4000:]
            time.sleep(3)
        # A job of finance that git moves to health (below), made by an older
        # pass: its key with the agent finance.
        add_retrying([tool, "exec", names["gateway"], "node", "/app/openclaw.mjs", "automations", "add",
                      "--agent", "finance", "--declaration-key", "flux:checkup-reminder", "--name", "checkup-reminder",
                      "--cron", "0 9 * * 1", "--session", "isolated", "--message", "an old task", "--no-deliver"])
        # The sync container: the config and the scripts, /tmp, and a scratch
        # state on /tmp for the device identity of the CLI.
        run([tool, "run", "-d", "--quiet", "--name", names["sync"], "--network", f"container:{names['gateway']}",
             *base, *env, "-e", "OPENCLAW_STATE_DIR=/tmp/state", "-e", "TZ=UTC", "-e", f"TELEGRAM_ALLOW_FROM={CHAT}",
             "-v", f"{work}/scripts:/scripts:ro", "--entrypoint", "sh", IMAGE, "/scripts/automations-sync.sh"])
        deadline = time.monotonic() + 300
        while not lab.checks():
            assert time.monotonic() < deadline, lab.log()[-20:]
            time.sleep(1)
        lab.first = lab.log()
        yield lab
    finally:
        for name in names.values():
            subprocess.run([tool, "container", "remove", "-f", name], capture_output=True, check=False)
        subprocess.run([tool, "network", "remove", net], capture_output=True, check=False)


def test_each_job_runs_as_its_agent_and_a_moved_job_leaves_its_old_agent(lab):
    # The lines of the first pass first, so a failed pass shows them.
    for line in ["automations-sync key=monthly-close agent=finance result=ok state=on",
                 "automations-sync key=checkup-reminder agent=health result=ok state=on",
                 "automations-sync key=checkup-reminder agent=finance result=removed",
                 "automations-sync result=ok jobs=2"]:
        assert line in lab.first, "\n".join([*lab.first, lab.refused()])
    jobs = lab.jobs()
    assert jobs[("finance", "flux:monthly-close")]["enabled"]
    assert jobs[("health", "flux:checkup-reminder")]["enabled"]
    assert ("finance", "flux:checkup-reminder") not in jobs


def test_the_check_writes_the_home_overrides_and_passes(lab):
    assert lab.first[-1] == "session-check result=ok homes=2"
    for home in sorted(household.HOMES):
        row = lab.sessions(home.split(":")[1])[home]
        assert row["communication"] == {"receive": "always"}
        assert row["effectiveCommunication"]["receive"] == "always"


@pytest.mark.parametrize("path, value, reason", [
    (("session", "communication", "receive"), "ask", "default-receive"),
    (("tools", "agentToAgent", "enabled"), False, "sends"),
    (("agents", "entries", "finance", "tools", "agentToAgent", "send"), ["health"], "sends agent=finance"),
    (("tools", "sessions", "visibility"), "all", "visibility"),
    (("agents", "defaults", "sandbox", "sessionToolsVisibility"), "spawned", "visibility"),
])
def test_a_live_setting_that_differs_from_git_fails_the_check(lab, path, value, reason):
    """The gateway keeps its config; the check reads another file as git, with
    one value changed. So each comparison sees the live value."""
    config = json.loads((lab.work / "config/openclaw.json").read_text())
    node = config
    for key in path[:-1]:
        node = node[key]
    assert node[path[-1]] != value
    node[path[-1]] = value
    lab.write("other.json", json.dumps(config))
    assert lab.check("other.json") == f"session-check result=failed reason={reason}"
    assert lab.check() == "session-check result=ok homes=2"


def test_an_override_on_a_direct_chat_fails_the_check_until_it_is_cleared(lab):
    lab.call("sessions.patch", {"key": DIRECT, "communication": {"receive": "always"}})
    try:
        assert lab.check() == "session-check result=failed reason=override agent=finance overrides=1"
    finally:
        lab.call("sessions.patch", {"key": DIRECT, "communication": None})
    assert lab.check() == "session-check result=ok homes=2"
    # The session is there, with no override.
    assert "communication" not in lab.sessions("finance")[DIRECT]


def test_an_override_on_an_archived_session_fails_the_check(lab):
    key = "agent:health:direct:adult2"
    made = lab.call("sessions.patch", {"key": key, "communication": {"receive": "ask"}})
    lab.call("sessions.patch", {"key": key, "archived": True, "expectedSessionId": made["entry"]["sessionId"]})
    # Only a list with the archived sessions shows it.
    assert key not in {s["key"] for s in lab.call("sessions.list", {"agentId": "health"})["sessions"]}
    try:
        assert lab.check() == "session-check result=failed reason=override agent=health overrides=1"
    finally:
        lab.call("sessions.patch", {"key": key, "communication": None})
    assert lab.check() == "session-check result=ok homes=2"


def test_a_home_override_cleared_in_a_chat_comes_back_from_git(lab):
    home = "agent:finance:main"
    lab.call("sessions.patch", {"key": home, "communication": None})
    assert lab.check() == "session-check result=ok homes=2"
    assert lab.sessions(home.split(":")[1])[home]["communication"] == {"receive": "always"}


@pytest.mark.parametrize("text", ["{", '{"homes": [{"session": "agent:finance:main", "receive": "never"}]}'])
def test_a_homes_file_that_is_not_valid_fails_the_check_and_writes_nothing(lab, text):
    good = (lab.work / "config/homes.json").read_text()
    lab.write("homes.json", text)
    try:
        assert lab.check() == "session-check result=failed reason=bad-homes"
    finally:
        lab.write("homes.json", good)
    assert lab.check() == "session-check result=ok homes=2"


def test_the_log_holds_no_session_key_and_no_value(lab):
    for line in lab.log():
        if line.startswith("session-check "):
            assert re.fullmatch(r"session-check result=(ok homes=\d+|failed reason=[a-z-]+"
                                r"( agent=[a-z0-9-]+)?( overrides=\d+)?)", line), line
    text = "\n".join(lab.log())
    assert CHAT not in text and "agent:" not in text and PASSWORD not in text


def test_the_line_is_a_row_of_the_platform_results():
    """The pattern of the Vector rule agent_platform_results takes the
    check and its result from the line."""
    (pattern,) = re.findall(r"r'(\^\(\?P<check>[^']+)'", VECTOR.read_text())
    for line in ("session-check result=ok homes=2", "session-check result=failed reason=override agent=finance"):
        m = re.match(pattern, line)
        assert m and m["check"] == "session-check" and m["result"] in ("ok", "failed"), (pattern, line)


def test_a_profile_of_the_shared_store_fails_the_check(lab):
    """Last: the lab has no way to take the profile out again. A key saved
    through the gateway with no profile id goes to the shared store, and each
    agent inherits it."""
    run([lab.tool, "exec", lab.names["gateway"], "node", "/app/openclaw.mjs", "gateway", "call",
         "models.authSetApiKey", "--params", json.dumps({"provider": "litellm", "apiKey": "test-shared",
                                                          "agentId": "health"}), "--json"], check=False)
    assert lab.check() == "session-check result=failed reason=profiles agent=coordinator"
