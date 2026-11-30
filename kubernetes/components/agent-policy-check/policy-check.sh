#!/bin/sh
# The policy check of an agent pod (Design Doc of effort 0007 in tnwks-coe,
# section 4.2.7): an init container, so a failed check stops the start of the
# gateway. The pod then stays in Init:CrashLoopBackOff, not ready, and
# AgentPlatformWorkloadNotReady fires after 10 minutes.
#
# For each agent of the config (agents.entries), in the order of the config:
# - `openclaw policy check --agent <id> --json` with the policy file of the
#   config map (plugins.entries.policy.config: its path, and its hash, so a
#   policy file that is not the reviewed one fails as well). The rules are the
#   allow and deny lists of each agent, the sandbox mode and backend,
#   workspaceOnly, the exec host and elevated (policy.jsonc beside
#   openclaw.json).
# - `openclaw sandbox explain --agent <id> --json`: the config as the gateway
#   resolves it gives the agent's main session a sandbox, in mode all, on the
#   OpenShell backend, with elevated off.
#
# It reads the config only: no state, no secret, no network. It prints one
# line, with check ids and agent ids only, never a tool list or a value:
#   policy-check result=ok agents=<n>
#   policy-check result=failed reason=<code> [agent=<id>] [findings=<check ids>]
#     [exit=<code>]
# The reasons: no-config, no-policy (the policy plugin, its path or its hash
# is not set, or the file is not there), no-agents, policy (a finding, or the
# command failed twice: findings=error/<type>, or none, with the exit code of
# the second try), explain (the command failed twice: exit=<code> of the
# second try), sandbox (a value of explain is not the expected one).
# agent= names the run of the loop: OpenClaw 2026.11.12 reports the findings
# of each agent in each run, so the first run stops at a finding of any agent.
# A failed init container restarts, so a passing error of the CLI costs one
# restart of the check, not a pod that stays down.
set -u

CONFIG=${OPENCLAW_CONFIG_PATH:-/home/node/config/openclaw.json}
OUT=${POLICY_CHECK_TMP:-/tmp}

oc() { timeout 120 node /app/openclaw.mjs "$@"; }

fail() {
  echo "policy-check result=failed $*"
  exit 1
}

# The sandbox of one agent as the gateway sees it. The explain command is
# tried a second time, after 5 seconds, only when the command itself fails
# (an exit that is not 0, the time out included): a start under load can
# make it fail once. An answer that is not the expected sandbox fails at
# once, with no second try. Two failed commands fail the check, with the
# exit code of the second.
explain_agent() {
  oc sandbox explain --agent "$1" --json > "$OUT/policy-explain.json" 2> /dev/null
  code=$?
  if [ "$code" -ne 0 ]; then
    sleep 5
    oc sandbox explain --agent "$1" --json > "$OUT/policy-explain.json" 2> /dev/null
    code=$?
  fi
  [ "$code" -eq 0 ] || fail reason=explain agent="$1" exit="$code"
  node -e '
    const o = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
    const s = o.sandbox || {};
    const ok = o.agentId === process.argv[2] && s.mode === "all" && s.backend === "openshell"
      && s.sessionIsSandboxed === true && (o.elevated || {}).enabled === false;
    process.exit(ok ? 0 : 1);' "$OUT/policy-explain.json" "$1" 2> /dev/null || fail reason=sandbox agent="$1"
}

[ -r "$CONFIG" ] || fail reason=no-config

# The agent ids, one per line, after a check of the policy entry: on, with a
# path to a file that is there and a hash.
agents=$(node -e '
  const fs = require("fs");
  let c;
  try { c = JSON.parse(fs.readFileSync(process.argv[1], "utf8")); } catch (e) { process.exit(2); }
  const p = ((c.plugins || {}).entries || {}).policy || {};
  const cfg = p.config || {};
  const allow = (c.plugins || {}).allow || [];
  if (p.enabled !== true || cfg.enabled === false || !allow.includes("policy")
      || typeof cfg.path !== "string" || !cfg.path.startsWith("/") || !fs.existsSync(cfg.path)
      || typeof cfg.expectedHash !== "string" || !/^sha256:[0-9a-f]{64}$/.test(cfg.expectedHash)) process.exit(3);
  const ids = Object.keys((c.agents || {}).entries || {});
  if (!ids.length || ids.some((id) => !/^[a-z0-9-]+$/.test(id))) process.exit(4);
  console.log(ids.join("\n"));' "$CONFIG")
case $? in
  0) ;;
  3) fail reason=no-policy ;;
  4) fail reason=no-agents ;;
  *) fail reason=no-config ;;
esac

# One run of the policy command for one agent: its exit code in `code`, and
# in `result` "ok none", "finding <check ids>" (a rule of the policy fails:
# at least one finding with a check id), or "failed <ids>" (the command
# itself failed: an error/<type> entry or no finding, or its answer can not
# be read, then "failed unreadable").
policy_run() {
  oc policy check --agent "$1" --json > "$OUT/policy-check.json" 2> /dev/null
  code=$?
  result=$(node -e '
    const o = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
    // The sorted check ids of the findings, comma separated.
    const ids = [...new Set((o.findings || []).map((f) => String(f.checkId || "unknown")))].sort();
    const finding = ids.length > 0;
    // A failure of the command itself: {ok: false, error: {type}}.
    if (o.error) ids.push("error/" + String(o.error.type || "unknown"));
    const pass = o.ok === true && ids.length === 0 && process.argv[2] === "0";
    console.log((pass ? "ok" : finding ? "finding" : "failed") + " " + (ids.join(",") || "none"));' \
    "$OUT/policy-check.json" "$code" 2> /dev/null) || result="failed unreadable"
}

# The policy of one agent. As the explain step, the command is tried a second
# time, after 5 seconds, only when the command itself fails (an error of the
# CLI, an answer that can not be read, or an exit that is not 0 with no
# finding, the time out included). A finding of a rule fails at once, with
# no second try. Two failed commands fail the check, with the error type and
# the exit code of the second.
policy_agent() {
  policy_run "$1"
  if [ "${result%% *}" = failed ]; then
    sleep 5
    policy_run "$1"
  fi
  case $result in
    ok\ *) ;;
    "failed unreadable") fail reason=policy agent="$1" exit="$code" ;;
    *) fail reason=policy agent="$1" findings="${result#* }" exit="$code" ;;
  esac
}

n=0
for id in $agents; do
  policy_agent "$id"
  explain_agent "$id"
  n=$((n + 1))
done
rm -f "$OUT/policy-check.json" "$OUT/policy-explain.json"
echo "policy-check result=ok agents=$n"
