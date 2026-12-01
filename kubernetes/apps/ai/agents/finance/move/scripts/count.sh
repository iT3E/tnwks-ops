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
#   move-count result=ok, or move-count result=failed reason=<kind>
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
const { execFileSync } = require("child_process");
const fail = (reason) => { console.log("move-count result=failed reason=" + reason); process.exit(1); };
const cli = (args) => execFileSync("timeout", ["120", "node", "/app/openclaw.mjs", ...args],
  { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], maxBuffer: 256 * 1024 * 1024 });
const call = (method, params) => JSON.parse(cli(["gateway", "call", method, "--params", JSON.stringify(params), "--json"]));
const agent = process.env.AGENT;
const rows = [];
let offset = 0;
for (let page = 0; ; page++) {
  let r;
  try {
    r = call("sessions.list", { agentId: agent, archived: "all", limit: 100, offset });
    if (!Array.isArray(r.sessions) || page > 1000) throw new Error();
  } catch { fail("sessions"); }
  rows.push(...r.sessions);
  if (!r.hasMore) break;
  if (typeof r.nextOffset !== "number" || r.nextOffset <= offset) fail("sessions");
  offset = r.nextOffset;
}
const kinds = {};
let total = 0;
for (const s of rows) {
  if (typeof s.key !== "string" || !s.key.startsWith("agent:" + agent + ":")) fail("session-agent");
  let n;
  try {
    const h = call("chat.history", { sessionKey: s.key, limit: 1000 });
    n = typeof h.totalMessages === "number" ? h.totalMessages : (Array.isArray(h.messages) ? h.messages.length : NaN);
    if (!Number.isInteger(n)) throw new Error();
    if (typeof h.totalMessages !== "number" && n >= 1000) fail("history-limit");
  } catch { fail("history"); }
  const kind = s.key.split(":")[2] || "none";
  kinds[kind] = kinds[kind] || { sessions: 0, messages: 0 };
  kinds[kind].sessions++;
  kinds[kind].messages += n;
  total += n;
}
console.log(`move-count agent=${agent} sessions=${rows.length} messages=${total}`);
for (const k of Object.keys(kinds).sort()) {
  if (!/^[a-z0-9_-]+$/.test(k)) fail("session-kind");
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
# hits are counts only.
hits=""
for q in budget bill account transaction savings receipt; do
  n=$(timeout 120 node /app/openclaw.mjs memory search --agent "$AGENT" --query "$q" --max-results 50 --json 2>/dev/null \
    | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{const j=JSON.parse(s.slice(s.indexOf("{")));
      const r=Array.isArray(j)?j:j.results;console.log(Array.isArray(r)?r.length:"failed")}catch{console.log("failed")}})')
  hits="$hits${hits:+,}$n"
done
echo "move-count hits=$hits"
case "$hits" in
  *failed*) echo "move-count result=failed reason=search"; exit 1 ;;
esac
echo "move-count result=ok"
