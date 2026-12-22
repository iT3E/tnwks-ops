#!/bin/sh
# The automations-sync container of an agent pod. It makes the scheduled jobs
# of the product equal to the list in git (automations.json in the config of
# the agent), so Flux stays the source of the schedule.
#
# The product keeps its jobs in its state database, and only a running
# gateway changes them (its CLI, `openclaw automations`). It has no config
# key for them. Its own declared jobs (the heartbeat, the job of memory-core)
# carry a declaration key: an add with a key that is there already updates
# that job, with the same id. This script uses the same way, with the keys
# "flux:<key>":
# - each job of the list: an add with its key (made, or set back to git);
# - each job of the product with a key "flux:..." that is not in the list:
#   removed. A job with another key, or with none (made in a chat), stays.
#
# The list: {"jobs": [{"key", "cron", "message", "enabled", "agentId",
# "accountId"}, ...]}, with "agentId" optional ("main" when it is not there)
# and "accountId" optional: the Telegram account that sends the result of a
# run. With no "accountId", OpenClaw takes the account of the last turn of
# the main session of the agent, then its binding, then the default account
# of the gateway, so an agent with its own bot in a gateway of more than one
# names it. A list
# that is not there (no file) declares nothing, and the script changes
# nothing. A list that the script can't read or parse, or with one bad
# entry, changes nothing either: the pass stops with a failed line, so a
# broken file never removes a job. {"jobs": []} is a list with no job, and
# removes each "flux:" job.
#
# On and off ("enabled" of an entry). Git decides, in one way:
# - "enabled": false: the job is off. The sync turns it off at each pass.
# - "enabled": true: the sync turns the job on when it is made, and when the
#   value in git changes from false to true. Between two such changes, a job
#   that is off (the owner turned it off in a chat, or the scheduler did
#   after errors) stays off: its line says state=stopped. To turn it on
#   again: by hand (`openclaw automations enable`), or false and then true
#   in git.
# The value of git of the last pass is in the description of the job
# ("git enabled=true|false"), so the sync sees a change. A chat can edit
# that field, so the sync never turns on a job that is there, is off, and
# has no value it can read: it holds as a stop of the owner, and its line
# says "state=stopped note=no-git-value" once (the sync then writes the
# value). To turn on a job, the sync first writes "true" and then enables
# it; when the enable fails, it writes "false" again, so the next pass tries
# again. When that write fails too, the job stays off (stopped), never on.
#
# Each job of the list: an agent turn of its agent ("main" by default) in a
# new session
# ("isolated"), at the time of the cron expression in the zone TZ of this
# container, and its answer goes to the owner's chat (the one id of
# TELEGRAM_ALLOW_FROM). The message of the job is in git, so it is neutral:
# it names a file of the workspace, and the owner writes the task in that
# file.
#
# At the start it waits for the gateway on loopback, at most WAIT seconds.
# Then it does the sync, and again each EVERY seconds, so a change made in a
# chat goes back to git within EVERY seconds. A pass that fails comes again
# after RETRY seconds, then after twice as long each time, up to EVERY: at a
# start of the pod the gateway answers on loopback some seconds before it
# takes a change of a job (OpenClaw 2026.11.10: "Agent main has not
# completed startup inspection"), so the first pass can fail. A change of the list starts
# the pod again (the ConfigMap gets a new name, so the pod template
# changes), so it is in at once. The CLI output can hold the
# chat id and the message, so it goes nowhere. The lines:
# - one for each job: "automations-sync key=<key> result=ok
#   state=on|off|stopped", "... result=removed" or "... result=failed", with
#   " agent=<id>" after the key for a job of an agent other than main. A
#   failed add has " reason=<code>" after "result=failed" (add_job below;
#   add-output when the add answered with output that does not parse). The
#   product keeps a declaration key for each agent, so a job is its agent
#   and its key: a job that moves to another agent is made there, and the
#   job of the old agent is removed;
# - one for each pass: "automations-sync result=ok jobs=<n>", or
#   "automations-sync result=failed reason=<reason>" (bad-list, list, job,
#   connect, no-zone, no-chat). A missing zone or chat changes nothing, and
#   its line comes again each EVERY seconds until the pod starts with it.
#   The alert AgentAutomationsSyncFailed reads this line
#   (docs/apps/agent-platform.md, "Alerts");
# - "automations-sync result=none" when there is no list.
#
# The session check (Design Doc of effort 0007 in tnwks-coe, section 4.2.7,
# controls 2, 3, 4 and 13), only when the config has homes.json:
# {"homes": [{"session": "<session key>", "receive": "always|ask"}, ...]}.
# After each pass of the sync (or each EVERY seconds, when there is no
# list), and after RETRY seconds and longer when it failed, as a failed pass,
# through the gateway RPC on loopback:
# - sessions.patch writes the receive setting of each Home session of the
#   file (it makes the session when it is not there);
# - config.get: the default receive, and the live agentToAgent and session
#   visibility values, equal openclaw.json;
# - sessions.list, with each page and the archived sessions, for each agent
#   of a Home: each Home has its setting, and no other session of that agent
#   has a communication override;
# - models.authStatus for each agent of the config: its one profile is
#   "<provider>:<agent id>" of its own store, and no profile comes from the
#   shared store ("inherited").
# One line, with no session key and no value: "session-check result=ok
# homes=<n>", or "session-check result=failed reason=<reason>" with
# " agent=<id>" when it is of one agent (bad-homes, home, config,
# default-receive, sends, visibility, sessions, no-home, override, profiles).
# The alerts AgentSessionCheckFailed and AgentSessionCheckStale read it.
# With no homes.json the script does no session check, as before. With the
# argument "session-check" it runs one check and exits (below).
set -u

LIST=/home/node/config/automations.json
HOMES=/home/node/config/homes.json
WAIT=600
EVERY=3600
RETRY=60
PREFIX="flux:"

oc() { timeout 60 node /app/openclaw.mjs "$@"; }

idle() {
  # No exit: a restart loop would add nothing, and the pod stays up.
  while true; do sleep 3600; done
}

# The same, with the failed line again at each pass, so the alert holds
# until the fault is fixed.
fail_each_pass() {
  while true; do
    echo "automations-sync result=failed reason=$1"
    sleep "$EVERY"
  done
}

if [ ! -e "$LIST" ] && [ ! -e "$HOMES" ]; then
  echo "automations-sync result=none"
  idle
fi
if [ -e "$LIST" ] && [ -z "${TZ:-}" ]; then
  fail_each_pass no-zone
fi
if [ -e "$LIST" ] && [ -z "${TELEGRAM_ALLOW_FROM:-}" ]; then
  fail_each_pass no-chat
fi

# The jobs of the list, one per line: key, cron, message (base64, so a space
# or a quote is safe in the shell), enabled, agent and account ("-" for
# none). It exits 1, and prints
# nothing, when the file can't be read or parsed, has no "jobs" list, or has
# one bad entry or a key twice for one agent.
declared() {
  node -e '
    const b = (s) => Buffer.from(String(s), "utf8").toString("base64");
    let l;
    try { l = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")); } catch (e) { process.exit(1); }
    if (!l || !Array.isArray(l.jobs)) process.exit(1);
    const out = [], seen = new Set();
    for (const j of l.jobs) {
      const agent = j && j.agentId === undefined ? "main" : (j || {}).agentId;
      if (!j || typeof j !== "object" || !/^[a-z0-9-]+$/.test(j.key || "")
          || typeof agent !== "string" || !/^[a-z0-9-]+$/.test(agent) || seen.has(agent + "/" + j.key)
          || typeof j.cron !== "string" || !j.cron.trim() || typeof j.message !== "string"
          || !j.message.trim() || typeof j.enabled !== "boolean"
          || (j.accountId !== undefined
              && (typeof j.accountId !== "string" || !/^[a-z0-9-]+$/.test(j.accountId)))) process.exit(1);
      seen.add(agent + "/" + j.key);
      out.push([j.key, b(j.cron), b(j.message), String(j.enabled), agent, j.accountId || "-"].join(" "));
    }
    if (out.length) console.log(out.join("\n"));' "$LIST"
}

# The jobs of the product with the prefix, one per line: "<agent>/<key
# without prefix> <id> <enabled> <git value of the last pass, or none>", from
# the JSON of the list on stdin.
existing() {
  node -e '
    const o = JSON.parse(require("fs").readFileSync(0, "utf8"));
    const p = process.argv[1];
    for (const j of o.jobs || []) {
      const k = j.declarationKey || "";
      if (!k.startsWith(p)) continue;
      const m = /^git enabled=(true|false)$/.exec(j.description || "");
      const agent = typeof j.agentId === "string" && j.agentId ? j.agentId : "main";
      console.log([agent + "/" + k.slice(p.length), j.id, j.enabled === true, m ? m[1] : "none"].join(" "));
    }' "$PREFIX"
}

dec() { printf %s "$1" | base64 -d; }

# The add of one job, with the arguments of automations add; the output goes
# to $made. The gateway publishes the model runtime of its agents after it
# is ready (the post-ready sidecars of OpenClaw 2026.11.12). An add in that
# window fails before it stores anything, with "invalid cron.add params:
# prepared model runtime publication was superseded". That error alone is
# tried again, up to five tries in all, after 2, 4, 8 and 16 seconds. Any
# other error fails the add at once. A failed add sets $add_reason to a code
# of a fixed set, never to the text of the error (it can hold the chat id or
# the message): add-timeout (no answer in 60 s), add-superseded (the error
# above, after the fifth try), add-invalid (another refusal of the params),
# add-gateway (no gateway to call) or add-other.
SUPERSEDED="prepared model runtime publication was superseded"
add_job() {
  tries=1
  add_reason=
  while true; do
    if made=$(oc automations add "$@" 2> /tmp/automations-add.err); then
      return 0
    else
      code=$?
    fi
    if [ "$code" = 124 ]; then
      add_reason=add-timeout
    elif grep -q "$SUPERSEDED" /tmp/automations-add.err; then
      add_reason=add-superseded
    elif grep -q "invalid cron.add params" /tmp/automations-add.err; then
      add_reason=add-invalid
    elif grep -q -e "gateway closed" -e "ECONNREFUSED" /tmp/automations-add.err; then
      add_reason=add-gateway
    else
      add_reason=add-other
    fi
    if [ "$tries" -ge 5 ] || [ "$add_reason" != add-superseded ]; then
      return 1
    fi
    sleep $((1 << tries))
    tries=$((tries + 1))
  done
}

sync() {
  if ! list=$(declared); then
    echo "automations-sync result=failed reason=bad-list"
    return
  fi
  if ! out=$(oc automations list --all --json 2>/dev/null) || ! have=$(printf '%s\n' "$out" | existing); then
    echo "automations-sync result=failed reason=list"
    return
  fi
  keys=" "
  jobs=0
  failed=0
  # Each line: a key and base64 fields, so the word split is safe.
  for line in $(printf '%s\n' "$list" | tr ' ' ','); do
    key=${line%%,*}
    rest=${line#*,}
    cron=$(dec "${rest%%,*}")
    rest=${rest#*,}
    message=$(dec "${rest%%,*}")
    rest=${rest#*,}
    enabled=${rest%%,*}
    rest=${rest#*,}
    agent=${rest%%,*}
    account=${rest#*,}
    # The agent in the lines of a job of an agent other than main.
    who=
    if [ "$agent" != main ]; then who=" agent=$agent"; fi
    keys="$keys$agent/$key "
    jobs=$((jobs + 1))
    # "<id> <enabled> <git value>" of the job, or nothing for a new one.
    old=$(printf '%s\n' "$have" | awk -v k="$agent/$key" '$1 == k { print $2, $3, $4 }')
    set -- --agent "$agent" --declaration-key "$PREFIX$key" --name "$key" \
      --description "git enabled=$enabled" --cron "$cron" --tz "$TZ" --session isolated \
      --message "$message" --announce --channel telegram --to "$TELEGRAM_ALLOW_FROM" --json
    if [ "$account" != - ]; then set -- "$@" --account "$account"; fi
    if [ -z "$old" ] && [ "$enabled" = false ]; then set -- "$@" --disabled; fi
    if ! add_job "$@" \
      || ! now=$(printf '%s\n' "$made" | node -e '
          const j = JSON.parse(require("fs").readFileSync(0, "utf8")).job;
          console.log(j.id + " " + (j.enabled === true));' 2>/dev/null); then
      echo "automations-sync key=$key$who result=failed reason=${add_reason:-add-output}"
      failed=$((failed + 1))
      continue
    fi
    id=${now%% *}
    on=${now#* }
    was=${old##* }
    state=on
    note=
    if [ "$enabled" = false ]; then
      state=off
      if [ "$on" = true ] && ! oc automations disable "$id" > /dev/null 2>&1; then state=failed; fi
    elif [ "$on" = false ]; then
      if [ -n "$old" ] && [ "$was" = true ]; then
        state=stopped
      elif [ -n "$old" ] && [ "$was" = none ]; then
        # No value to read (a chat edited the description): a stop of the
        # owner. The edit below writes the value, so this line comes once.
        state=stopped
        note=" note=no-git-value"
      elif ! oc automations edit "$id" --description "git enabled=true" > /dev/null 2>&1; then
        state=failed
      elif ! oc automations enable "$id" > /dev/null 2>&1; then
        # Back to false, so the next pass tries again. If this fails too,
        # the job stays off: a stop, never a job on by mistake.
        oc automations edit "$id" --description "git enabled=false" > /dev/null 2>&1
        state=failed
      else
        was=true
      fi
    fi
    # An add keeps the description of a job that is there, so the git value
    # of this pass goes in with an edit (a display field: it does not stop a
    # run). A turn-on wrote it already, before the enable.
    if [ "$state" != failed ] && [ "$was" != "$enabled" ] \
      && ! oc automations edit "$id" --description "git enabled=$enabled" > /dev/null 2>&1; then
      state=failed
    fi
    if [ "$state" = failed ]; then
      echo "automations-sync key=$key$who result=failed"
      failed=$((failed + 1))
    else
      echo "automations-sync key=$key$who result=ok state=$state$note"
    fi
  done
  # An agent and a key are [a-z0-9-] and an id is a UUID, so the word split
  # is safe.
  for line in $(printf '%s\n' "$have" | awk 'NF { print $1 "," $2 }'); do
    pair=${line%%,*}
    id=${line#*,}
    agent=${pair%%/*}
    key=${pair#*/}
    who=
    if [ "$agent" != main ]; then who=" agent=$agent"; fi
    case "$keys" in
      *" $pair "*) ;;
      *)
        if oc automations rm "$id" --json > /dev/null 2>&1; then
          echo "automations-sync key=$key$who result=removed"
        else
          echo "automations-sync key=$key$who result=failed"
          failed=$((failed + 1))
        fi
        ;;
    esac
  done
  if [ "$failed" -gt 0 ]; then
    echo "automations-sync result=failed reason=job jobs=$jobs failed=$failed"
  else
    echo "automations-sync result=ok jobs=$jobs"
  fi
}

# The session check: one line (see the head of this file). The gateway
# calls go through the CLI, with the token or password of the gateway in the
# env, and their output goes nowhere but this check.
session_check() {
  HOMES_FILE=$HOMES node - <<'JS'
const fs = require("fs");
const { execFileSync } = require("child_process");
const done = (line) => { console.log("session-check result=" + line); process.exit(0); };
const fail = (reason, agent) => done("failed reason=" + reason + (agent ? " agent=" + agent : ""));
const call = (method, params, ...flags) => JSON.parse(execFileSync("timeout", ["60", "node", "/app/openclaw.mjs", "gateway",
  "call", method, "--params", JSON.stringify(params), "--json", ...flags],
  { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], maxBuffer: 64 * 1024 * 1024 }));
const get = (o, path) => path.reduce((a, k) => (a === null || a === undefined ? undefined : a[k]), o);
const canon = (v) => Array.isArray(v) ? v.map(canon) : v && typeof v === "object"
  ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, canon(v[k])])) : v;
const same = (a, b) => JSON.stringify(canon(a)) === JSON.stringify(canon(b));
const agentOf = (key) => key.split(":")[1];

let homes;
try {
  homes = JSON.parse(fs.readFileSync(process.env.HOMES_FILE, "utf8")).homes;
  if (!Array.isArray(homes) || homes.length === 0) throw new Error();
  for (const h of homes) {
    if (!h || Object.keys(h).length !== 2 || typeof h.session !== "string"
        || !/^agent:[a-z0-9-]+:[a-z0-9:._-]+$/.test(h.session) || !["always", "ask"].includes(h.receive)) {
      throw new Error();
    }
  }
  if (new Set(homes.map((h) => h.session)).size !== homes.length) throw new Error();
} catch { fail("bad-homes"); }
let git;
try { git = JSON.parse(fs.readFileSync(process.env.OPENCLAW_CONFIG_PATH, "utf8")); } catch { fail("config"); }

// The Home overrides from git.
for (const h of homes) {
  try {
    if (call("sessions.patch", { key: h.session, communication: { receive: h.receive } }).ok !== true) throw new Error();
  } catch { fail("home", agentOf(h.session)); }
}

// The live config: the default receive, the sends and the visibility. With
// --admin: the CLI asks for operator.read only, and for that scope the gateway
// leaves these three out of its answer. The call only reads.
let live;
try {
  live = call("config.get", {}, "--admin").runtimeConfig;
  if (!live || typeof live !== "object") throw new Error();
} catch { fail("config"); }
const ids = Object.keys(get(git, ["agents", "entries"]) || {});
if (!same(Object.keys(get(live, ["agents", "entries"]) || {}).sort(), [...ids].sort())) fail("config");
const receive = get(git, ["session", "communication", "receive"]);
if (!receive || get(live, ["session", "communication", "receive"]) !== receive) fail("default-receive");
if (!same(get(live, ["tools", "agentToAgent"]), get(git, ["tools", "agentToAgent"]))) fail("sends");
for (const a of ids) {
  const path = ["agents", "entries", a, "tools", "agentToAgent"];
  if (!same(get(live, path), get(git, path))) fail("sends", a);
}
for (const path of [["tools", "sessions"], ["agents", "defaults", "sandbox", "sessionToolsVisibility"],
                    ...ids.flatMap((a) => [["agents", "entries", a, "tools", "sessions"],
                                           ["agents", "entries", a, "sandbox", "sessionToolsVisibility"]])]) {
  if (!same(get(live, path), get(git, path))) fail("visibility", path[1] === "entries" ? path[2] : undefined);
}

// Each session of each agent of a Home, archived ones too, page by page.
for (const a of [...new Set(homes.map((h) => agentOf(h.session)))]) {
  const rows = [];
  let offset = 0;
  for (let page = 0; ; page++) {
    let r;
    try {
      r = call("sessions.list", { agentId: a, archived: "all", limit: 100, offset });
      if (!Array.isArray(r.sessions) || page > 1000) throw new Error();
    } catch { fail("sessions", a); }
    if (get(r, ["defaults", "communication", "receive"]) !== receive) fail("default-receive", a);
    rows.push(...r.sessions);
    if (!r.hasMore) break;
    if (typeof r.nextOffset !== "number" || r.nextOffset <= offset) fail("sessions", a);
    offset = r.nextOffset;
  }
  const mine = homes.filter((h) => agentOf(h.session) === a);
  for (const h of mine) {
    const row = rows.find((s) => s.key === h.session);
    if (!row || get(row, ["communication", "receive"]) !== h.receive
        || get(row, ["effectiveCommunication", "receive"]) !== h.receive) fail("no-home", a);
  }
  const others = rows.filter((s) => !mine.some((h) => h.session === s.key)
    && s.communication && typeof s.communication === "object" && Object.keys(s.communication).length > 0);
  if (others.length > 0) done(`failed reason=override agent=${a} overrides=${others.length}`);
}

// The model profiles: each agent's own, and none from the shared store.
for (const a of ids) {
  let profiles;
  try {
    const r = call("models.authStatus", { agentId: a });
    if (r.unavailable || !Array.isArray(r.providers)) throw new Error();
    profiles = r.providers.flatMap((p) => (p.profiles || []).map((x) => ({ ...x, provider: p.provider })));
  } catch { fail("profiles", a); }
  if (profiles.length !== 1 || profiles[0].profileId !== `${profiles[0].provider}:${a}`
      || profiles[0].source === "inherited") fail("profiles", a);
}
done("ok homes=" + homes.length);
JS
}

# `automations-sync.sh session-check`: one session check now, with its exit
# code (0 on ok), and no sync: for a check by hand in the container, and for
# the tests.
if [ "${1:-}" = session-check ]; then
  line=$(session_check)
  echo "$line"
  case "$line" in
    "session-check result=ok"*) exit 0 ;;
    *) exit 1 ;;
  esac
fi

deadline=$(($(date +%s) + WAIT))
until oc automations status > /dev/null 2>&1; do
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "automations-sync result=failed reason=connect"
    deadline=$(($(date +%s) + EVERY))
  fi
  sleep 10
done

# The wait after a failed pass or session check: RETRY, twice as long each
# time, at most EVERY.
first_pause() { if [ "$RETRY" -lt "$EVERY" ]; then echo "$RETRY"; else echo "$EVERY"; fi; }
pause=$(first_pause)
if [ ! -e "$LIST" ]; then echo "automations-sync result=none"; fi
while true; do
  last=
  if [ -e "$LIST" ]; then
    lines=$(sync)
    printf '%s\n' "$lines"
    last=$(printf '%s\n' "$lines" | tail -n 1)
  fi
  if [ -e "$HOMES" ]; then
    # A failed check comes again after the same pause as a failed pass, so
    # a passing fault at the start of the pod (the gateway still prepares
    # the model profiles) clears within RETRY seconds.
    check=$(session_check)
    echo "$check"
    case "$check" in "session-check result=failed"*) last=$check ;; esac
  fi
  case "$last" in
    "automations-sync result=failed"* | "session-check result=failed"*)
      sleep "$pause"
      pause=$((pause * 2))
      if [ "$pause" -gt "$EVERY" ]; then pause=$EVERY; fi
      ;;
    *)
      pause=$(first_pause)
      sleep "$EVERY"
      ;;
  esac
done
