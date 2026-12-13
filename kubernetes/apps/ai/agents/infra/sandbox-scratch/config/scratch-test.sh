#!/bin/sh
# scratch-test: the owner runbook of tnwks-ops PR 3044 (steps 1 to 8 and
# cleanup step 1) as one unattended Job, for task 5.0 of effort 0017 (issue
# 3031). The agent that runs the test has no exec in the cluster, so Flux
# applies this Job and the agent reads its log.
#
# The scratch gateway runs here as a background process, with a new, empty
# state directory for each phase, so each phase starts with an empty
# registry. The Deployment sandbox-scratch stays at replicas 0. The scratch
# share is mounted at /scratch-share for the checks that the runbook made on
# the NFS server: the pre-file, the marker and the sums.
#
# Safety: it refuses to start when the OpenShell gateway has any sandbox
# other than the one of infra, or does not list the one of infra. It never passes the name of infra, or its
# claim, to a command. It deletes only through sandbox-reset.sh, which
# refuses that name too.
#
# Each step logs "scratch-test step=<n> result=<ok|fail> ...". The last line
# is "scratch-test result=PASS" or "scratch-test result=FAIL". PASS: the files
# read back (7, 7b), the sums match (7c), the sandbox is on workspace-scratch
# (3, 7d), the reset took the live create branch (5), and the negative
# control shows the seed (8c).
#
# Before any call it refuses when the work, workspace, home or temp
# directory, or a directory above it, is open to a group or others with no
# sticky bit: OpenClaw refuses its state, temp and log roots there (the first
# run, scratch-test, lost its file log and its gateway exited).
#
# Each phase runs the gateway on its own writable copy of openclaw.json,
# without OPENCLAW_CONFIG_READONLY (scratch-test-2 exited 78 on a startup
# config write), and logs "config-diff-<phase>: <what OpenClaw changed>". The
# test is about seeding, not about config writes; infra stays read-only.
set -u

INFRA=oc-1xq4os1q6gv2p7xa
E=${OPENSHELL_GATEWAY_ENDPOINT:?not set}
DIR=${SCRATCH_DIR:-/scratch}
SHARE=${SCRATCH_SHARE:-/scratch-share}
WORK=${SCRATCH_WORK:-/work}
RUN=${SCRATCH_RUN:-/scratch-run}
WS=${SCRATCH_WS:-/scratch-ws}
TLS=${OPENSHELL_TLS:-/openshell-tls}
APP=${OPENCLAW_APP:-/app/openclaw.mjs}
N=
GW=
PH=
FAILED=no
FINISHED=no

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
inv() { node "$DIR/invoke.mjs" "$@" 2>&1; }
# The config keys that differ between two openclaw.json files (comments and
# trailing commas stripped), on one line; "none" when they are the same.
cfg_diff() {
  node -e '
const fs = require("fs");
const read = (p) => JSON.parse(fs.readFileSync(p, "utf8").replace(/^\s*\/\/.*$/gm, "").replace(/,(\s*[}\]])/g, "$1"));
const flat = (o, p, out) => {
  if (o && typeof o === "object" && !Array.isArray(o)) {
    for (const k of Object.keys(o)) flat(o[k], p ? p + "." + k : k, out);
  } else {
    out[p] = JSON.stringify(o);
  }
  return out;
};
try {
  const a = flat(read(process.argv[1]), "", {});
  const b = flat(read(process.argv[2]), "", {});
  const keys = [...new Set([...Object.keys(a), ...Object.keys(b)])].sort();
  const d = keys.filter((k) => a[k] !== b[k]).map((k) => k + ": " + (a[k] ?? "-") + " -> " + (b[k] ?? "-"));
  console.log(d.length ? d.join("; ").slice(0, 600) : "none");
} catch (e) {
  console.log("unreadable: " + String(e.message).slice(0, 200));
}
' "$1" "$2"
}
cfg_note() {
  [ -n "$1" ] || return 0
  log "config-diff-$1: $(cfg_diff "$DIR/openclaw.json" "$WORK/state-$1/openclaw.json" 2>&1 | head -n 1)"
}
valid() { [ "$1" != "$INFRA" ] && printf '%s\n' "$1" | grep -Eqx 'oc-[0-9a-z]{16}'; }
short() { printf '%s' "$1" | tr '\n' ' ' | cut -c1-300; }

gw_start() {
  st=$WORK/state-$1
  mkdir -p "$st"
  PH=$1
  # A writable copy of the config for this phase (see the top of this file).
  cp "$DIR/openclaw.json" "$st/openclaw.json" && chmod 0600 "$st/openclaw.json" || return 1
  env -u OPENCLAW_CONFIG_READONLY OPENCLAW_CONFIG_PATH="$st/openclaw.json" OPENCLAW_STATE_DIR="$st" XDG_CACHE_HOME="$st/.cache" OPENCLAW_GATEWAY_TOKEN="$(cat "$RUN/key")" \
    node "$APP" gateway > "$WORK/gateway-$1.log" 2>&1 &
  GW=$!
  for _ in $(seq 1 150); do
    if node -e 'fetch("http://127.0.0.1:18789/").then(() => process.exit(0), () => process.exit(1))' 2>/dev/null; then
      return 0
    fi
    kill -0 "$GW" 2>/dev/null || break
    sleep 2
  done
  # The exit code, the stdout log, and the file log of OpenClaw (under the
  # temp root, or under the state dir when the temp root is refused).
  rc=running
  if ! kill -0 "$GW" 2>/dev/null; then
    wait "$GW"
    rc=$?
    GW=
  fi
  log "gateway-$1 exit=$rc"
  tail -n 20 "$WORK/gateway-$1.log"
  for f in $(find "${TMPDIR:-/tmp}/openclaw" "$st" -name 'openclaw-*.log' -type f 2>/dev/null); do
    log "file-log=$f"
    tail -n 40 "$f" | cut -c1-400
    log "file-log warn and error lines, the last 15:"
    grep -E '"logLevelId": ?[4-6]|"logLevelName": ?"(WARN|ERROR|FATAL)"' "$f" | tail -n 15 | cut -c1-600
  done
  cfg_note "$1"
  return 1
}

gw_stop() {
  [ -n "$GW" ] || return 0
  kill "$GW" 2>/dev/null
  wait "$GW" 2>/dev/null
  GW=
  cfg_note "$PH"
}

finish() {
  [ "$FINISHED" = no ] || exit 1
  FINISHED=yes
  gw_stop
  if [ -n "$N" ] && valid "$N"; then
    if out=$(sh "$DIR/sandbox-reset.sh" delete "$N" 2>&1); then
      log "step=cleanup result=ok deleted=$N"
    else
      log "step=cleanup result=fail $(short "$out")"
      FAILED=yes
    fi
    log "owner: kubectl -n agents-infra delete pvc workspace-default--$N"
  fi
  for f in "$WORK"/gateway-*.log; do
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
mkdir -p "$WORK" "$RUN" "$WS"
# The client certificate of the OpenShell gateway, where its CLI reads it.
mtls=$HOME/.config/openshell/gateways/https___openshell.agents-infra.svc.cluster.local_8080/mtls
mkdir -p "$mtls"
cp "$TLS/ca.crt" "$TLS/tls.crt" "$TLS/tls.key" "$mtls/" || stop 0 "no client certificate"
chmod 0600 "$mtls"/*
# The bearer value of /tools/invoke on loopback; invoke.mjs reads it here.
od -An -tx1 -N32 /dev/urandom | tr -d ' \n' > "$RUN/key"
# The host workspace. OpenClaw seeds each sandbox that it creates from it.
printf 'seeded by OpenClaw from the host workspace\n' > "$WS/HOST-SEED-0017"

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
ok 0 "the directories are private; the sandbox of infra is listed and is the only one; the scratch share is mounted"

# 1. The live create branch of the OpenShell CLI.
if os sandbox create --help 2>&1 | grep -Eq '^[[:space:]]*--detach([[:space:]]|$)'; then
  branch=detach
else
  branch=true
fi
ok 1 "branch=$branch"

# 2. A pre-file, then OpenClaw creates the scratch sandbox (and seeds it).
printf 'pre\n' > "$SHARE/PRE-0017" || stop 2 "cannot write the scratch share"
gw_start a || stop 2 "gateway a did not start"
out=$(inv ls '{"path":"."}')
printf '%s\n' "$out" | grep -q HOST-SEED-0017 || stop 2 "ls: $(short "$out")"
if [ -e "$SHARE/PRE-0017" ]; then pre=kept; else pre=removed; fi
ok 2 "OpenClaw created the sandbox; ls shows HOST-SEED-0017; PRE-0017 $pre"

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

# 4. The marker and a note, and their sums on the share.
inv write '{"path":"MARKER-0017","content":"0017 marker"}' > /dev/null || stop 4 "write MARKER-0017"
inv write '{"path":"notes/a.md","content":"0017 note"}' > /dev/null || stop 4 "write notes/a.md"
[ "$(cat "$SHARE/MARKER-0017" 2>/dev/null)" = "0017 marker" ] || stop 4 "MARKER-0017 is not on the share"
[ "$(cat "$SHARE/notes/a.md" 2>/dev/null)" = "0017 note" ] || stop 4 "notes/a.md is not on the share"
(cd "$SHARE" && sha256sum MARKER-0017 notes/a.md) > "$WORK/sums" || stop 4 "sha256sum"
ok 4 "sums $(cut -c1-16 "$WORK/sums" | tr '\n' ' ')"

# 5. sandbox-reset deletes the sandbox and creates it again.
gw_stop
out=$(sh "$DIR/sandbox-reset.sh" "$N" 2>&1) || stop 5 "sandbox-reset.sh: $(short "$out")"
got=$(printf '%s\n' "$out" | sed -n 's/.*created again, branch \([a-z]*\)$/\1/p')
[ "$got" = "$branch" ] || stop 5 "branch=$got, step 1 found $branch"
ok 5 "reset $N branch=$got"

# 6. A new gateway with an empty registry.
gw_start b || stop 6 "gateway b did not start"
ok 6 "gateway b, new state"

# 7. OpenClaw finds the sandbox with sandbox get and does not seed.
out=$(inv read '{"path":"MARKER-0017"}')
printf '%s' "$out" | grep -q '0017 marker' || stop 7 "read MARKER-0017: $(short "$out")"
ok 7 "MARKER-0017 read back"
out=$(inv read '{"path":"notes/a.md"}')
printf '%s' "$out" | grep -q '0017 note' || stop 7b "read notes/a.md: $(short "$out")"
ok 7b "notes/a.md read back"
(cd "$SHARE" && sha256sum -c "$WORK/sums") > /dev/null 2>&1 || stop 7c "the sums differ"
ok 7c "the sums match"
o=$(others)
[ "$o" = "$N" ] || stop 7d "sandboxes: $(short "$o")"
[ -f "$SHARE/HOST-SEED-0017" ] || stop 7d "HOST-SEED-0017 is not on the scratch share"
ok 7d "only $N; HOST-SEED-0017 and the sums (7c) on the mounted workspace-scratch"
log "step=7e result=info seed-lines=$(grep -ci seed "$WORK/gateway-b.log") (extra evidence only)"

# 8. Negative control: OpenClaw creates the sandbox itself and seeds.
gw_stop
out=$(sh "$DIR/sandbox-reset.sh" delete "$N" 2>&1) || stop 8 "sandbox-reset.sh delete: $(short "$out")"
ok 8 "deleted $N with sandbox-reset.sh delete"
gw_start c || stop 8b "gateway c did not start"
ok 8b "gateway c, new state"
out=$(inv ls '{"path":"."}')
printf '%s' "$out" | grep -q HOST-SEED-0017 || stop 8c "ls: $(short "$out")"
if printf '%s' "$out" | grep -q MARKER-0017 || [ -e "$SHARE/MARKER-0017" ] || [ -e "$SHARE/notes" ]; then
  stop 8c "the marker survived: the control failed"
fi
ok 8c "OpenClaw created $N and seeded: MARKER-0017 and notes/ are gone"
finish done
