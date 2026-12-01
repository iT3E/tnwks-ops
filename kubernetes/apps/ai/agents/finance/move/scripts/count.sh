#!/bin/sh
# The count script of the move of the finance agent (Design Doc of effort
# 0007, section 4.3.2, steps 2, 5 and 11). It prints numbers only (R6): no
# session key, no name of a file, no text.
#
#   count.sh <agent id> <workspace dir> [<vault dir> ...]
#
# It runs as a runbook command in a container of a pod whose gateway runs on
# loopback (the CLI of the image, with the token or the password of that
# gateway in its env), piped from git on stdin:
#   kubectl -n <ns> exec -i <pod> -c <container> -- sh -s -- <args> < count.sh
# Each CLI call takes a scratch state directory, so the CLI writes nothing
# (no device identity) into the state of the gateway.
#
# The lines:
#   move-count agent=<id> sessions=<n> messages=<n>
#   move-count kind=<kind> sessions=<n> messages=<n>   (one for each kind of
#     session key, the word after agent:<id>:, such as main, telegram or
#     explicit; a Home or a job of the target shows as its own kind)
#   move-count notes=<n> personal-files=<n> vault-notes=<n>
#   move-count hits=<n>,<n>,<n>,<n>,<n>,<n>   (memory search, six fixed words)
#   move-count result=ok, or move-count result=failed reason=<kind> cause=<cause>
# The cause is one fixed word (timeout, unreachable, auth, owner, not-found,
# shape or other), never text of the CLI. Each CLI call is read only and
# runs up to three times, 10 seconds apart: a gateway that has just started
# can refuse a call for a moment. A count that still fails is run again
# (runbook); it never prints a partial set as ok.
# The reader compares two outputs line by line: each line but the agent id
# must be the same. With MOVE_COUNT_HITS=skip (the rename gateway of step 5:
# its index is stale until the household rebuilds it, and it has no network)
# the hits line says hits=skipped.
set -u
AGENT=${1:?agent id}
WORKSPACE=${2:?workspace dir}
shift 2
export OPENCLAW_STATE_DIR=/tmp/move-count-cli
mkdir -p "$OPENCLAW_STATE_DIR"
chmod 0700 "$OPENCLAW_STATE_DIR"

AGENT="$AGENT" node -e '
const { spawnSync } = require("child_process");
const fail = (reason, cause) => {
  console.log("move-count result=failed reason=" + reason + " cause=" + (cause || "other"));
  process.exit(1);
};
// One fixed word for a failed call, from its exit status and stderr.
const causeOf = (r) => {
  const e = String(r.stderr || "");
  if (r.status === 124) return "timeout";
  if (/ECONNREFUSED|not reachable|ECONNRESET|socket hang up|closed before/i.test(e)) return "unreachable";
  if (/unauthori[sz]ed|forbidden|pairing|token mismatch/i.test(e)) return "auth";
  if (/Cannot admit|state ownership/i.test(e)) return "owner";
  if (/not found|unknown session/i.test(e)) return "not-found";
  return "other";
};
const sleep = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
// A gateway call, read only: up to three tries, 10 s apart. It returns the
// parsed JSON or throws an Error whose message is one fixed cause word.
const call = (method, params) => {
  let cause = "other";
  for (let i = 0; i < 3; i++) {
    if (i) sleep(10000);
    const r = spawnSync("timeout", ["120", "node", "/app/openclaw.mjs", "gateway", "call", method,
      "--params", JSON.stringify(params), "--json"],
      { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], maxBuffer: 256 * 1024 * 1024 });
    if (r.status === 0) {
      try { return JSON.parse(r.stdout); } catch { cause = "shape"; continue; }
    }
    cause = causeOf(r);
  }
  throw new Error(cause);
};
const agent = process.env.AGENT;
const rows = [];
let offset = 0;
for (let page = 0; ; page++) {
  let r;
  try {
    r = call("sessions.list", { agentId: agent, archived: "all", limit: 100, offset });
  } catch (e) { fail("sessions", e.message); }
  if (!Array.isArray(r.sessions) || page > 1000) fail("sessions", "shape");
  rows.push(...r.sessions);
  if (!r.hasMore) break;
  if (typeof r.nextOffset !== "number" || r.nextOffset <= offset) fail("sessions");
  offset = r.nextOffset;
}
const kinds = {};
let total = 0;
for (const s of rows) {
  if (typeof s.key !== "string" || !s.key.startsWith("agent:" + agent + ":")) fail("session-agent", "shape");
  let h;
  try {
    h = call("chat.history", { sessionKey: s.key, limit: 1000 });
  } catch (e) { fail("history", e.message); }
  const n = typeof h.totalMessages === "number" ? h.totalMessages : (Array.isArray(h.messages) ? h.messages.length : NaN);
  if (!Number.isInteger(n)) fail("history", "shape");
  if (typeof h.totalMessages !== "number" && n >= 1000) fail("history-limit", "shape");
  const kind = s.key.split(":")[2] || "none";
  kinds[kind] = kinds[kind] || { sessions: 0, messages: 0 };
  kinds[kind].sessions++;
  kinds[kind].messages += n;
  total += n;
}
console.log(`move-count agent=${agent} sessions=${rows.length} messages=${total}`);
for (const k of Object.keys(kinds).sort()) {
  if (!/^[a-z0-9_-]+$/.test(k)) fail("session-kind", "shape");
  console.log(`move-count kind=${k} sessions=${kinds[k].sessions} messages=${kinds[k].messages}`);
}
' || exit 1

notes=$(find "$WORKSPACE" -maxdepth 1 -type f -name MEMORY.md 2>/dev/null | wc -l)
notes=$((notes + $(find "$WORKSPACE/memory" -type f -name '*.md' 2>/dev/null | wc -l)))
personal=$(find "$WORKSPACE/users" -type f -name '*.md' 2>/dev/null | wc -l)
vault=0
for v in "$@"; do
  vault=$((vault + $(find "$v" -type f -name '*.md' 2>/dev/null | wc -l)))
done
echo "move-count notes=$notes personal-files=$personal vault-notes=$vault"

if [ "${MOVE_COUNT_HITS:-}" = skip ]; then
  echo "move-count hits=skipped"
  echo "move-count result=ok"
  exit 0
fi
# Six fixed words of a household finance corpus. The words are in git; the
# hits are counts only. The search runs in the scratch state: its first call
# indexes the corpus of the agent there, so it gets 300 seconds, and each
# search gets up to three tries, 10 seconds apart.
search() {
  timeout 300 node /app/openclaw.mjs memory search --agent "$AGENT" --query "$1" --max-results 50 --json 2>/dev/null \
    | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{const j=JSON.parse(s.slice(s.indexOf("{")));
      const r=Array.isArray(j)?j:j.results;console.log(Array.isArray(r)?r.length:"failed")}catch{console.log("failed")}})'
}
hits=""
for q in budget bill account transaction savings receipt; do
  n=failed
  for try in 1 2 3; do
    [ "$try" = 1 ] || sleep 10
    n=$(search "$q")
    [ "$n" = failed ] || break
  done
  hits="$hits${hits:+,}$n"
done
echo "move-count hits=$hits"
case "$hits" in
  *failed*) echo "move-count result=failed reason=search cause=other"; exit 1 ;;
esac
echo "move-count result=ok"
