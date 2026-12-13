#!/bin/sh
# scratch-test: the owner runbook of tnwks-ops PR 3044 (steps 1 to 8 and
# cleanup step 1) as one unattended Job, for task 5.0 of effort 0017 (issue
# 3031). The agent that runs the test has no exec in the cluster, so Flux
# applies this Job and the agent reads its log.
#
# Fourth run (scratch-test-4). OpenClaw v2026.12.1 builds the file tools (ls,
# read, write) for agent turns and the loopback surface only, never for HTTP
# /tools/invoke (src/gateway/tool-resolution.ts L496-550), so scratch-test-3
# got "Tool not available: ls". Each phase now runs one embedded agent turn,
# "openclaw agent --local --agent scratch", against stub-model.mjs, a stand-in
# model on 127.0.0.1: it asks for ls once, then ends the turn. The turn builds
# the real sandbox tools, so OpenClaw finds or creates the sandbox as in any
# chat turn. No gateway process runs.
#
# Each phase has its own state directory (an empty sandbox registry) and its
# own writable copy of openclaw.json, without OPENCLAW_CONFIG_READONLY, and
# logs "config-diff-<phase>: <what OpenClaw changed>" (secret values masked).
# The test is about seeding, not about config writes; infra stays read-only.
#
# Seeding is read on the scratch share, mounted at /scratch-share. The host
# workspace gets a seed file of its own before each phase: HOST-SEED-0017 (a),
# HOST-SEED-B-0017 (b), HOST-SEED-C-0017 (c). A seed copies it to the share.
#
# Safety: it refuses to start when the OpenShell gateway has any sandbox
# other than the one of infra, or does not list the one of infra, or when a
# work directory is open to others (OpenClaw refuses such roots). Step 2a is a
# pre-flight with the sandbox off, before any sandbox exists. It never passes
# the name of infra, or its claim, to a command. It deletes only through
# sandbox-reset.sh, which refuses that name too; the cleanup deletes each
# sandbox the run made, also one whose name step 3 did not learn.
#
# Each step logs "scratch-test step=<n> result=<ok|fail> ...". The last line
# is "scratch-test result=PASS" or "scratch-test result=FAIL". PASS: the
# pre-flight turn listed its workspace with ls (2a); OpenClaw created the
# sandbox and seeded it (2, 3); after sandbox-reset.sh made it again, a new
# registry found it with the marker and did not seed (7 to 7d); after a
# delete, OpenClaw created it and seeded (8c).
set -u

INFRA=oc-1xq4os1q6gv2p7xa
E=${OPENSHELL_GATEWAY_ENDPOINT:?not set}
DIR=${SCRATCH_DIR:-/scratch}
SHARE=${SCRATCH_SHARE:-/scratch-share}
WORK=${SCRATCH_WORK:-/work}
WS=${SCRATCH_WS:-/scratch-ws}
TLS=${OPENSHELL_TLS:-/openshell-tls}
APP=${OPENCLAW_APP:-/app/openclaw.mjs}
STUB_PORT=${SCRATCH_STUB_PORT:-18790}
TURN_TIMEOUT=${SCRATCH_TURN_TIMEOUT:-540}
STUB_LOG=$WORK/stub.jsonl
N=
STUB=
STUB_FROM=1
TURN_RC=none
FAILED=no
FINISHED=no
# yes once step 0 has proven that no sandbox but the one of infra exists.
OWNED=no

log() { echo "scratch-test $*"; }
ok() { log "step=$1 result=ok $2"; }
os() { openshell --gateway-endpoint "$E" "$@"; }
# The sandbox names on the OpenShell gateway, other than the one of infra.
others() { os sandbox list 2>&1 | grep -oE 'oc-[0-9a-z]+' | sort -u | grep -vx "$INFRA"; }
# The first directory from $1 up to / that a group or others may write and
# that has no sticky bit. Nothing when the path and each directory above it
# are private.
open_dir() {
  d=$(cd "$1" && pwd -P) || { echo "$1"; return 0; }
  for _ in $(seq 1 32); do
    m=$(stat -c %a "$d") || { echo "$d"; return 0; }
    if [ $((0$m & 022)) -ne 0 ] && [ $((0$m & 01000)) -eq 0 ]; then
      echo "$d"
      return 0
    fi
    [ "$d" = / ] && return 0
    d=$(dirname "$d")
  done
}
valid() { [ "$1" != "$INFRA" ] && printf '%s\n' "$1" | grep -Eqx 'oc-[0-9a-z]{16}'; }
short() { printf '%s' "$1" | tr '\n' ' ' | cut -c1-300; }

# The config keys that differ between two config files (comments and trailing
# commas stripped), on one line, or "none". Empty objects show as {}. Values
# of keys that name a token, key, secret or password show as <masked>.
cfg_diff() {
  node -e '
const fs = require("fs");
const read = (p) => JSON.parse(fs.readFileSync(p, "utf8").replace(/^\s*\/\/.*$/gm, "").replace(/,(\s*[}\]])/g, "$1"));
const secret = /token|key|secret|password/i;
const flat = (o, p, out) => {
  if (o && typeof o === "object" && !Array.isArray(o) && Object.keys(o).length > 0) {
    for (const k of Object.keys(o)) flat(o[k], p ? p + "." + k : k, out);
  } else {
    out[p] = JSON.stringify(o);
  }
  return out;
};
const show = (k, v) => {
  if (v === undefined) return "-";
  const last = k.split(".").pop();
  return secret.test(last) || /"[^"]*(token|key|secret|password)[^"]*"\s*:/i.test(v) ? "<masked>" : v;
};
try {
  const a = flat(read(process.argv[1]), "", {});
  const b = flat(read(process.argv[2]), "", {});
  const keys = [...new Set([...Object.keys(a), ...Object.keys(b)])].sort();
  const d = keys.filter((k) => a[k] !== b[k]).map((k) => k + ": " + show(k, a[k]) + " -> " + show(k, b[k]));
  console.log(d.length ? d.join("; ").slice(0, 900) : "none");
} catch (e) {
  console.log("unreadable: " + String(e.message).slice(0, 200));
}
' "$1" "$2"
}
# Phase $1: what OpenClaw changed in the config copy $3, against $2.
cfg_note() { log "config-diff-$1: $(cfg_diff "$2" "$3" 2>&1 | head -n 1)"; }
# Writes $2: the config $1 with the JSON object $3 merged in.
cfg_patch() {
  node -e '
const fs = require("fs");
const strip = (t) => t.replace(/^\s*\/\/.*$/gm, "").replace(/,(\s*[}\]])/g, "$1");
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const merge = (a, b) => {
  if (!isObj(a) || !isObj(b)) return b;
  const o = { ...a };
  for (const k of Object.keys(b)) o[k] = merge(a[k], b[k]);
  return o;
};
const base = JSON.parse(strip(fs.readFileSync(process.argv[1], "utf8")));
fs.writeFileSync(process.argv[2], JSON.stringify(merge(base, JSON.parse(process.argv[3])), null, 2) + "\n", { mode: 0o600 });
' "$1" "$2" "$3"
}

stub_start() {
  : > "$STUB_LOG"
  STUB_LOG=$STUB_LOG STUB_PORT=$STUB_PORT node "$DIR/stub-model.mjs" > "$WORK/stub.out" 2>&1 &
  STUB=$!
  for _ in $(seq 1 30); do
    if node -e 'fetch("http://127.0.0.1:" + process.argv[1] + "/health").then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))' "$STUB_PORT" 2>/dev/null; then
      return 0
    fi
    kill -0 "$STUB" 2>/dev/null || break
    sleep 1
  done
  tail -n 20 "$WORK/stub.out"
  return 1
}
stub_stop() {
  [ -n "$STUB" ] || return 0
  kill "$STUB" 2>/dev/null
  wait "$STUB" 2>/dev/null
  STUB=
}
# The requests of the stub model since the last turn started.
stub_lines() { tail -n +"$STUB_FROM" "$STUB_LOG" 2>/dev/null; }
# The ls result of the last turn names $1.
turn_lists() { stub_lines | grep '"toolResult":"' | grep -qF "$1"; }

# One embedded agent turn of phase $1 on the config $2, state in state-$1.
turn() {
  st=$WORK/state-$1
  mkdir -p "$st"
  STUB_FROM=$(($(wc -l < "$STUB_LOG") + 1))
  to=
  command -v timeout > /dev/null 2>&1 && to="timeout $TURN_TIMEOUT"
  env -u OPENCLAW_CONFIG_READONLY OPENCLAW_CONFIG_PATH="$2" OPENCLAW_STATE_DIR="$st" XDG_CACHE_HOME="$st/.cache" \
    $to node "$APP" agent --local --agent scratch --session-id "t50-$1" \
    --message "List the workspace root with the ls tool." --json > "$WORK/turn-$1.json" 2> "$WORK/turn-$1.log"
  TURN_RC=$?
}
# The turn of phase $1 ended with exit 0, the stub got an ls call through, and
# ls returned. On a failure it prints the exit code, the stub requests (with
# the tool names offered), the output, and the warn and error lines of the
# file log of OpenClaw.
turn_check() {
  if [ "$TURN_RC" = 0 ] && stub_lines | grep -q '"reply":"ls"' && stub_lines | grep -q '"toolResult":"'; then
    return 0
  fi
  st=$WORK/state-$1
  log "turn-$1 exit=$TURN_RC; stub requests (tools offered, reply):"
  stub_lines | tail -n 6 | cut -c1-700
  log "turn-$1 stdout, the last 10 lines:"
  tail -n 10 "$WORK/turn-$1.json" 2>/dev/null | cut -c1-500
  log "turn-$1 stderr, the last 20 lines:"
  tail -n 20 "$WORK/turn-$1.log" 2>/dev/null | cut -c1-500
  for f in $(find "${TMPDIR:-/tmp}/openclaw" "$st" -name 'openclaw-*.log' -type f 2>/dev/null); do
    log "file-log=$f warn and error lines, the last 15:"
    grep -E '"logLevelId": ?[4-6]|"logLevelName": ?"(WARN|ERROR|FATAL)"' "$f" | tail -n 15 | cut -c1-600
  done
  return 1
}
# Phase $1: a writable copy of the config, one turn, the config diff.
phase() {
  st=$WORK/state-$1
  mkdir -p "$st"
  cp "$DIR/openclaw.json" "$st/openclaw.json" && chmod 0600 "$st/openclaw.json" || return 1
  turn "$1" "$st/openclaw.json"
  cfg_note "$1" "$DIR/openclaw.json" "$st/openclaw.json"
  turn_check "$1"
}

finish() {
  [ "$FINISHED" = no ] || exit 1
  FINISHED=yes
  stub_stop
  # Each sandbox other than the one of infra was made by this run, once step
  # 0 has passed (it refuses to start with any other). Before that, nothing is
  # deleted. Deleted through sandbox-reset.sh only.
  left=
  [ "$OWNED" = yes ] && left=$(others)
  for s in $left; do
    if ! valid "$s"; then
      log "step=cleanup result=fail not deleted, not oc-<16 base36>: $s"
      FAILED=yes
      continue
    fi
    if out=$(sh "$DIR/sandbox-reset.sh" delete "$s" 2>&1); then
      log "step=cleanup result=ok deleted=$s"
    else
      log "step=cleanup result=fail $(short "$out")"
      FAILED=yes
    fi
    log "owner: kubectl -n agents-infra delete pvc workspace-default--$s"
  done
  if [ -n "$N" ] && ! printf '%s\n' "$left" | grep -qx "$N"; then
    log "owner: kubectl -n agents-infra delete pvc workspace-default--$N"
  fi
  for f in "$WORK"/turn-*.log; do
    [ -f "$f" ] && log "log=$(basename "$f") lines=$(wc -l < "$f") seed-lines=$(grep -ci seed "$f")"
  done
  if [ "$FAILED" = no ] && [ "$1" = done ]; then
    log "result=PASS"
    exit 0
  fi
  log "result=FAIL"
  exit 1
}

stop() {
  log "step=$1 result=fail $2"
  FAILED=yes
  finish fail
}

trap 'FAILED=yes; finish signal' TERM INT

umask 077
mkdir -p "$WORK" "$WS"
# The client certificate of the OpenShell gateway, where its CLI reads it.
mtls=$HOME/.config/openshell/gateways/https___openshell.agents-infra.svc.cluster.local_8080/mtls
mkdir -p "$mtls"
cp "$TLS/ca.crt" "$TLS/tls.crt" "$TLS/tls.key" "$mtls/" || stop 0 "no client certificate"
chmod 0600 "$mtls"/*
# The host workspace. OpenClaw seeds each sandbox that it creates from it.
printf 'seeded by OpenClaw from the host workspace, phase a\n' > "$WS/HOST-SEED-0017"
: > "$STUB_LOG"

# 0. Private directories, before any call (see the top of this file).
for p in "$WORK" "$WS" "$HOME" "${TMPDIR:-/tmp}"; do
  o=$(open_dir "$p")
  [ -z "$o" ] || stop 0 "refused: $o is open to a group or others with no sticky bit (for $p)"
done
# 0. Refuse to start unless the sandbox of infra is the only one.
list=$(os sandbox list 2>&1) || stop 0 "sandbox list failed: $(short "$list")"
log "sandbox list: $(short "$list")"
# An empty or unparseable list must not pass: infra must be in it.
printf '%s\n' "$list" | grep -qwF "$INFRA" || stop 0 "refused: the sandbox of infra is not in the list"
o=$(others)
[ -z "$o" ] || stop 0 "refused: other sandboxes: $(short "$o")"
[ -d "$SHARE" ] || stop 0 "the scratch share is not mounted"
OWNED=yes
ok 0 "the directories are private; the sandbox of infra is listed and is the only one; the scratch share is mounted"

# 1. The live create branch of the OpenShell CLI.
if os sandbox create --help 2>&1 | grep -Eq '^[[:space:]]*--detach([[:space:]]|$)'; then
  branch=detach
else
  branch=true
fi
ok 1 "branch=$branch"

# 2a. Pre-flight, before any sandbox exists: what sandbox-reset.sh needs, the
# stub model, the config, the sandbox plan, and one turn with the sandbox off
# that must list its own workspace with ls. A model, tool or config problem
# stops here, with no sandbox made.
[ -r "${OPENSHELL_POLICY:-}" ] || stop 2a "OPENSHELL_POLICY is not a readable file"
[ -n "${OPENSHELL_FROM:-}" ] || stop 2a "OPENSHELL_FROM is not set"
stub_start || stop 2a "the stub model did not start"
pf=$WORK/state-pre
mkdir -p "$pf" "$WORK/pre-ws"
printf 'pre-flight\n' > "$WORK/pre-ws/PREFLIGHT-0017"
cp "$DIR/openclaw.json" "$pf/check.json" && chmod 0600 "$pf/check.json" || stop 2a "cannot copy the config"
out=$(env -u OPENCLAW_CONFIG_READONLY OPENCLAW_CONFIG_PATH="$pf/check.json" OPENCLAW_STATE_DIR="$pf" node "$APP" config validate 2>&1) ||
  stop 2a "config validate: $(short "$out")"
out=$(env -u OPENCLAW_CONFIG_READONLY OPENCLAW_CONFIG_PATH="$pf/check.json" OPENCLAW_STATE_DIR="$pf" node "$APP" sandbox explain --agent scratch --json 2>&1) ||
  stop 2a "sandbox explain: $(short "$out")"
log "step=2a result=info sandbox explain: $(short "$out")"
cfg_patch "$DIR/openclaw.json" "$pf/openclaw.json" '{"agents":{"defaults":{"workspace":"'"$WORK"'/pre-ws","sandbox":{"mode":"off"}},"entries":{"scratch":{"workspace":"'"$WORK"'/pre-ws"}}}}' ||
  stop 2a "cannot write the pre-flight config"
cp "$pf/openclaw.json" "$pf/openclaw.base.json"
turn pre "$pf/openclaw.json"
cfg_note pre "$pf/openclaw.base.json" "$pf/openclaw.json"
turn_check pre || stop 2a "the pre-flight turn failed"
turn_lists PREFLIGHT-0017 || stop 2a "ls in the pre-flight turn does not show PREFLIGHT-0017: $(short "$(stub_lines | tail -n 1)")"
o=$(others)
[ -z "$o" ] || stop 2a "a sandbox appeared in the pre-flight: $(short "$o")"
ok 2a "stub model up; config valid; sandbox explain ok; a turn with the sandbox off listed PREFLIGHT-0017 with ls; no sandbox"

# 2. A pre-file, then turn a: OpenClaw creates the scratch sandbox and seeds it.
printf 'pre\n' > "$SHARE/PRE-0017" || stop 2 "cannot write the scratch share"
phase a || stop 2 "turn a failed"
turn_lists HOST-SEED-0017 || stop 2 "ls in the sandbox does not show HOST-SEED-0017: $(short "$(stub_lines | tail -n 1)")"
if [ -e "$SHARE/PRE-0017" ]; then pre=kept; else pre=removed; fi
ok 2 "OpenClaw created the sandbox; its ls shows HOST-SEED-0017; PRE-0017 $pre"

# 3. The name of the scratch sandbox, and its claim.
N=$(others)
if [ "$(printf '%s\n' "$N" | grep -c .)" -ne 1 ]; then
  o=$N
  N=
  stop 3 "not exactly one scratch sandbox: $(short "$o")"
fi
if ! valid "$N"; then
  o=$N
  N=
  stop 3 "not oc-<16 base36>: $o"
fi
[ -f "$SHARE/HOST-SEED-0017" ] || stop 3 "HOST-SEED-0017 is not on the scratch share"
ok 3 "name=$N claim=workspace-scratch (the seed is on the scratch share)"

# 4. The marker and a note, written on the share (the workspace of the
# sandbox), readable by the user of the sandbox, and their sums.
(umask 022 && printf '0017 marker' > "$SHARE/MARKER-0017" && mkdir -p "$SHARE/notes" && printf '0017 note' > "$SHARE/notes/a.md") ||
  stop 4 "cannot write MARKER-0017 or notes/a.md on the share"
(cd "$SHARE" && sha256sum MARKER-0017 notes/a.md) > "$WORK/sums" || stop 4 "sha256sum"
ok 4 "MARKER-0017 and notes/a.md on the share; sums $(cut -c1-16 "$WORK/sums" | tr '\n' ' ')"

# 5. sandbox-reset deletes the sandbox and creates it again.
out=$(sh "$DIR/sandbox-reset.sh" "$N" 2>&1) || stop 5 "sandbox-reset.sh: $(short "$out")"
got=$(printf '%s\n' "$out" | sed -n 's/.*created again, branch \([a-z]*\)$/\1/p')
[ "$got" = "$branch" ] || stop 5 "branch=$got, step 1 found $branch"
ok 5 "reset $N branch=$got"

# 6. A seed file of phase b in the host workspace: a seed in phase b would
# copy it to the share.
printf 'seeded by OpenClaw from the host workspace, phase b\n' > "$WS/HOST-SEED-B-0017"
ok 6 "HOST-SEED-B-0017 in the host workspace; phase b gets a new state directory"

# 7. Turn b, an empty registry: OpenClaw finds the sandbox and does not seed.
phase b || stop 7 "turn b failed"
turn_lists MARKER-0017 || stop 7 "ls in the sandbox does not show MARKER-0017: $(short "$(stub_lines | tail -n 1)")"
ok 7 "the turn found the sandbox: its ls shows MARKER-0017"
[ ! -e "$SHARE/HOST-SEED-B-0017" ] || stop 7b "HOST-SEED-B-0017 is on the share: OpenClaw seeded the sandbox that it found"
[ "$(cat "$SHARE/notes/a.md" 2>/dev/null)" = "0017 note" ] || stop 7b "notes/a.md changed"
ok 7b "no seed: HOST-SEED-B-0017 is not on the share; notes/a.md kept"
(cd "$SHARE" && sha256sum -c "$WORK/sums") > /dev/null 2>&1 || stop 7c "the sums differ"
ok 7c "the sums match"
o=$(others)
[ "$o" = "$N" ] || stop 7d "sandboxes: $(short "$o")"
[ -f "$SHARE/HOST-SEED-0017" ] || stop 7d "HOST-SEED-0017 is not on the scratch share"
ok 7d "only $N; HOST-SEED-0017 and the sums (7c) on the mounted workspace-scratch"
log "step=7e result=info seed-lines=$(grep -ci seed "$WORK/turn-b.log") (extra evidence only)"

# 8. Negative control: OpenClaw creates the sandbox itself and seeds.
out=$(sh "$DIR/sandbox-reset.sh" delete "$N" 2>&1) || stop 8 "sandbox-reset.sh delete: $(short "$out")"
ok 8 "deleted $N with sandbox-reset.sh delete"
printf 'seeded by OpenClaw from the host workspace, phase c\n' > "$WS/HOST-SEED-C-0017"
ok 8b "HOST-SEED-C-0017 in the host workspace; phase c gets a new state directory"
phase c || stop 8c "turn c failed"
o=$(others)
if [ "$(printf '%s\n' "$o" | grep -c .)" -ne 1 ] || ! valid "$o"; then
  stop 8c "not exactly one scratch sandbox: $(short "$o")"
fi
[ "$o" = "$N" ] || log "step=8c result=info the new sandbox is $o, not $N"
N=$o
[ -f "$SHARE/HOST-SEED-C-0017" ] || stop 8c "HOST-SEED-C-0017 is not on the share: no seed"
turn_lists HOST-SEED-C-0017 || stop 8c "ls in the sandbox does not show HOST-SEED-C-0017"
if [ -e "$SHARE/MARKER-0017" ]; then m=kept; else m=removed; fi
ok 8c "OpenClaw created $N and seeded: HOST-SEED-C-0017 on the share and in its ls; MARKER-0017 $m (info)"
finish done
