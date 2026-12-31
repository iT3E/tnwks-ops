#!/bin/sh
# sandbox-guard: the init container of a gateway that runs before anything
# can use a sandbox, at each start (tnwks-coe effort 0017).
#
# OpenClaw takes a sandbox that it finds by its name, whatever its image, and
# mode mirror of the OpenShell plugin empties the workspace of the sandbox
# before each upload (extensions/openshell/src/backend.ts, v2026.12.14). A
# sandbox of mode remote has a share as its workspace. So a gateway that goes
# back to mode mirror must not find such a sandbox. The admission policy of
# the shares does not see this case, as no pod is made.
#
# Mode mirror, in this order:
# 1. each sandbox of GUARD_SANDBOXES that is not proved to come from the
#    image of the config is deleted, and the guard checks that it is gone;
# 2. the UTC time of this start goes to the record .tnwks-mirror-start on the
#    state volume. The next move to a share needs it: a workspace that ran in
#    mode mirror is copied again;
# 3. one fixed line says that no sandbox of another image is left:
#    sandbox-guard result=ok mode=mirror other-image-sandboxes=0
# Mode remote: after the copy of share-move.sh in-place, for each agent, one
# sandbox of the image of the config that is proved to be on the share of its
# agent. The guard makes and starts it, as OpenClaw must do neither: it seeds
# each sandbox that it makes over the share, and it starts none.
#
# The mount of each share must have the export of that agent as its source.
#
# The share proof: a new random word in a new file, written through the mount
# of this container and read through the sandbox.
#
# The state of an agent is one line in .tnwks-share-move/AGENT/sandbox on the
# state volume, where no agent can write:
#   (no file)       absent: no proof passed since the copy. The gateway did not
#                   run in mode remote.
#   resetting OLD ORIGIN   a delete or create began. OLD is the ID of the
#                   sandbox at that time, or none. ORIGIN is absent when the
#                   state was absent, else held. A later reset does not change
#                   it. A sandbox with another ID than OLD held no work.
#   proved ID       the last proof of that sandbox passed.
#   failed ID       the sandbox can hold work, and its proof read a wrong value.
# A sandbox can hold work in the states proved and failed, and in resetting
# when it has the ID OLD and the origin is held. For each agent:
#   the read fails             stop, change nothing
#   no sandbox                 create it, in each state
#   absent, another image      reset, with no proof
#   any phase but Ready        start it and wait. Not Ready in time: reset when
#                              it holds no work, or when it is the sandbox of
#                              proved or resetting. Else stop
#   Ready, the proof passes    proved; with another image or policy, reset
#   Ready, a wrong value       it can hold work: failed, stop. Else reset
#   Ready, no answer           it can hold work: stop. Else reset
# One reset at most for each agent and start. A sandbox that can hold work is
# never deleted on a wrong value or on no answer: its files can be on another
# claim. When all are proved, the record .tnwks-mirror-start goes away, and
#    sandbox-guard result=ok mode=remote proved=<number of agents>
#
# A stop that needs a person keeps this container up for 10 minutes, so that
# this person can use its shell. Then the start fails, and the kubelet runs the
# guard again. The file /tmp/sandbox-guard.keep holds it for longer, and a
# delete of /tmp/sandbox-guard.hold ends it. The runbook has the steps ("The
# guard of mode remote stopped the start"), with two commands of this script:
#    sandbox-guard.sh delete AGENT=SANDBOX    deletes one sandbox. Only in the
#        container of a guard that waits: the gateway does not run then.
#    sandbox-guard.sh compare AGENT=SANDBOX   compares the files that the
#        sandbox has with those of the share. It changes nothing. Exit 0: the
#        same, 3: not the same, 1: no answer.
#
# The mode and the image come from the openclaw.json that the gateway reads.
# The proof is the annotation openclaw.ai/creation-source that OpenClaw sets
# when it creates a sandbox: v1:sha256 of the image and of the policy file
# (creation-source.ts). "openshell sandbox get" (0.1.10) has no field for the
# image. A sandbox made from another image, with another policy or with no
# annotation is not proved. In mode mirror the gateway holds the workspace, so
# OpenClaw makes such a sandbox again with its files.
#
# A read that fails, an answer that is not the JSON of that sandbox, a delete
# that is not confirmed or a record that can not be written stops the start
# (exit 1), and the kubelet runs the guard again.
#
# The whole guard has one deadline, 5 minutes after its start (40 minutes in
# mode remote, which starts and makes sandboxes), also when the sandbox gateway
# takes a call and never answers. At the deadline it stops the start and deletes nothing more (a delete that it sent before can still end):
#    sandbox-guard result=failed reason=deadline seconds=300 step=<step>
#
# Environment: OPENCLAW_CONFIG_PATH; GUARD_SANDBOXES, "<agent>=<sandbox>"
# split by spaces. The other variables below are for the tests.
set -eu
export LC_ALL=C

CONFIG=${OPENCLAW_CONFIG_PATH:?not set}
DATA=${DATA:-/home/node/data}
MOUNTED=${MOUNTED:-$DATA/state}
RECORD=$DATA/.tnwks-mirror-start
HOLD=${GUARD_HOLD_FILE:-/tmp/sandbox-guard.hold}
KEEP=${HOLD%.hold}.keep
command=${1:-start}
case "$command:$#" in
  start:0) SANDBOXES=${GUARD_SANDBOXES:?not set} ;;
  delete:2 | compare:2) SANDBOXES=$2 ;;
  *)
    echo "usage: sandbox-guard.sh [delete|compare AGENT=SANDBOX]" >&2
    exit 2
    ;;
esac

fail() {
  echo "sandbox-guard result=failed reason=$*" >&2
  exit 1
}

# The deadline, on the clock of the kernel that no time sync moves.
LIMIT=${GUARD_SECONDS:-300}
now() { cut -d. -f1 /proc/uptime; }
now | grep -Eqx '[0-9]+' || fail "clock"
end=$(($(now) + LIMIT))
# in_time STEP: stops the start when the deadline is over.
in_time() {
  [ "$(now)" -lt "$end" ] || fail "deadline seconds=$LIMIT step=$*"
}
# upto SECONDS COMMAND: at most that long, and never past the deadline.
upto() {
  left=$((end - $(now)))
  [ "$left" -gt 0 ] || return 124
  [ "$left" -le "$1" ] || left=$1
  shift
  timeout -k 5 "$left" "$@"
}
limited() { upto 60 "$@"; }

rest() { sleep 2; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The mode, the endpoint and the annotation of a sandbox of this config.
node -e '
  const fs = require("fs"), crypto = require("crypto");
  const sha = (b) => crypto.createHash("sha256").update(b).digest("hex");
  const c = JSON.parse(fs.readFileSync(process.argv[1], "utf8")).plugins.entries.openshell.config;
  for (const k of ["mode", "from", "gatewayEndpoint", "policy"])
    if (typeof c[k] !== "string" || !c[k] || /\s/.test(c[k])) throw new Error("no " + k);
  const ids = ["image:" + c.from, "sha256:" + sha(fs.readFileSync(c.policy))];
  const providers = c.providers || [];
  if (!providers.every((p) => /^[\w.-]+$/.test(p))) throw new Error("providers");
  console.log([c.mode, c.from, c.gatewayEndpoint, "v1:" + sha(JSON.stringify(ids)), c.policy, providers.join(" ")].join("\n"));
' "$CONFIG" > "$work/config" 2> "$work/error" || fail "config"
{ read -r mode && read -r from && read -r endpoint && read -r proof && read -r policy && read -r providers; } \
  < "$work/config" || fail "config"

for pair in $SANDBOXES; do
  printf '%s\n' "$pair" | grep -Eqx '[a-z]+=oc-[0-9a-z]{16}' || fail "bad-pair"
done
case "$mode:$from" in
  mirror:*tnwks-sandbox-image*) fail "image-of-mode-remote-in-mode-mirror" ;;
  mirror:*) ;;
  remote:ghcr.io/it3e/tnwks-sandbox-image:*@sha256:*)
    [ -n "${GUARD_SECONDS:-}" ] || LIMIT=2400
    end=$(($(now) + LIMIT))
    ;;
  remote:*) fail "image-of-mode-mirror-in-mode-remote" ;;
  *) fail "mode-unknown" ;;
esac

# The sandboxes. state NAME sets found to proved, other, absent or failed. For
# a sandbox that is there, id and phase are its ID and phase, or "-".
os() { limited openshell --gateway-endpoint "$endpoint" "$@"; }
state() {
  id=none
  phase=-
  if os sandbox get "$1" --output json > "$work/out" 2> "$work/error"; then
    reply=$(node -e '
      const s = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
      if (s.name !== process.argv[2]) throw new Error("name");
      const a = (s.annotations || {})["openclaw.ai/creation-source"];
      const word = (v, re) => (typeof v === "string" && re.test(v) ? v : "-");
      console.log(a === process.argv[3] ? "proved" : "other", word(s.id, /^[\w-]{8,}$/), word(s.phase, /^[A-Za-z]+$/));
    ' "$work/out" "$1" "$proof" 2> /dev/null) || reply="failed - -"
    found=${reply%% *}
    phase=${reply##* }
    id=${reply#* }
    id=${id% *}
  elif grep -qi 'sandbox not found' "$work/error"; then
    found=absent
  else
    found=failed
  fi
}

# look: reads the sandbox of this agent, and stops the start when it can not.
look() {
  for _ in $(seq 1 150); do
    in_time "read agent=$agent name=$name"
    state "$name"
    # In mode remote the ID and the phase decide.
    case "$mode:$id:$phase" in remote:-:* | remote:*:-) [ "$found" = absent ] || found=failed ;; esac
    [ "$found" = failed ] || return 0
    rest
  done
  in_time "read agent=$agent name=$name"
  fail "read agent=$agent name=$name"
}
# drop WHY: deletes the sandbox of this agent and checks that it is gone.
drop() {
  in_time "delete agent=$agent name=$name"
  echo "sandbox-guard agent=$agent name=$name result=deleting reason=$1"
  if ! os sandbox delete "$name" > /dev/null 2>&1; then
    in_time "delete agent=$agent name=$name"
    fail "delete agent=$agent name=$name"
  fi
  for _ in $(seq 1 60); do
    in_time "confirm agent=$agent name=$name"
    state "$name"
    [ "$found" != absent ] || break
    rest
  done
  [ "$found" = absent ] || in_time "confirm agent=$agent name=$name"
  [ "$found" = absent ] || fail "delete-not-confirmed agent=$agent name=$name"
  echo "sandbox-guard agent=$agent name=$name result=deleted"
}

# The two commands for a person (the runbook has the steps).
if [ "$command" != start ]; then
  agent=${SANDBOXES%%=*}
  name=${SANDBOXES#*=}
  share=$MOUNTED/workspace-$agent
  if [ "$command" = delete ]; then
    [ "$mode" = remote ] || fail "delete-refused mode=$mode"
    case " ${GUARD_SANDBOXES:-} " in *" $SANDBOXES "*) ;; *) fail "delete-refused not-a-sandbox-of-this-guard" ;; esac
    # The guard that waits. All containers of the pod share the process IDs
    # and the network, and the gateway starts only after the guard ends.
    PROC=${PROC:-/proc}
    guard=$(cat "$HOLD" 2> /dev/null) || fail "delete-refused no-guard-waits"
    case "$guard" in '' | *[!0-9]*) fail "delete-refused no-guard-waits" ;; esac
    { tr '\0' ' ' < "$PROC/$guard/cmdline"; } 2> /dev/null | grep -q 'sandbox-guard\.sh' || fail "delete-refused no-guard-waits"
    # 4965 is port 18789 of the gateway, 0A a socket that listens.
    if cat "$PROC/net/tcp" "$PROC/net/tcp6" 2> /dev/null | awk '$2 ~ /:4965$/ && $4 == "0A" { f = 1 } END { exit !f }'; then
      fail "delete-refused the-gateway-runs"
    fi
    look
    if [ "$found" = absent ]; then echo "sandbox-guard agent=$agent name=$name result=absent"; else drop asked-by-a-person; fi
    exit 0
  fi
  # The same list on both sides: the checksum of each file and the target of
  # each link. One line, as it goes through the shell of the sandbox.
  list='find . -name ".tnwks-*" -prune -o -type f -exec sha256sum {} + -o -type l -printf "link:%l  %p\n"'
  (cd "$share" && sh -c "$list") > "$work/share" || fail "compare-share agent=$agent"
  upto 1200 openshell --gateway-endpoint "$endpoint" sandbox exec --name "$name" --timeout 1200 --no-tty --no-login-shell \
    -- sh -c "cd /sandbox && $list" > "$work/sandbox" 2> "$work/error" || fail "compare-no-answer agent=$agent"
  sort "$work/share" > "$work/a"
  sort "$work/sandbox" > "$work/b"
  comm -13 "$work/a" "$work/b" > "$work/only"
  if [ -s "$work/only" ]; then
    echo "Not on the share, or not the same there:"
    cut -c1-400 "$work/only"
    echo "sandbox-guard compare agent=$agent result=differs files=$(grep -c '' "$work/only")"
    exit 3
  fi
  echo "sandbox-guard compare agent=$agent result=same files=$(grep -c '' "$work/b" || true)"
  exit 0
fi

if [ "$mode" = mirror ]; then
  # 1. The sandboxes.
  for pair in $SANDBOXES; do
    agent=${pair%%=*}
    name=${pair#*=}
    look
    case "$found" in
      proved) echo "sandbox-guard agent=$agent name=$name result=kept" ;;
      absent) echo "sandbox-guard agent=$agent name=$name result=absent" ;;
      *) drop image-not-proved ;;
    esac
  done

  # 2. The record of this start, whole or not there.
  in_time "record"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$RECORD.partial" || fail "record"
  limited sync "$RECORD.partial" 2> /dev/null || limited sync || fail "record"
  mv -T "$RECORD.partial" "$RECORD" || fail "record"

  # 3. The runbook looks for this line: do not change it.
  echo "sandbox-guard result=ok mode=mirror other-image-sandboxes=0"
  exit 0
fi

# Mode remote, from here on.
RUNBOOK='The guard of mode remote stopped the start'
READY=${GUARD_READY_SECONDS:-240}
WAIT=${GUARD_HOLD_SECONDS:-600}
MOUNTS=${MOUNTS:-/proc/mounts}
RESET=${RESET_SCRIPT:-/scripts/sandbox-reset.sh}
export OPENSHELL_GATEWAY_ENDPOINT="$endpoint" OPENSHELL_FROM="$from" OPENSHELL_POLICY="$policy" OPENSHELL_PROVIDERS="$providers"
rm -f "$HOLD" "$KEEP" || fail "hold-file"

say() { echo "sandbox-guard agent=$agent name=$name $*"; }
stop() { fail "$1 agent=$agent name=$name state=\"$known\""; }
# hold REASON: a stop that needs a person.
hold() {
  # With no hold file the guard does not wait.
  echo $$ > "$HOLD" || true
  echo "sandbox-guard result=failed reason=$1 agent=$agent name=$name state=\"$known\" runbook=\"$RUNBOOK\"" >&2
  until=$(($(now) + WAIT))
  while [ -e "$HOLD" ] && { [ "$(now)" -lt "$until" ] || [ -e "$KEEP" ]; }; do rest; done
  rm -f "$HOLD" "$KEEP"
  exit 1
}
flush() { limited sync "$1" 2> /dev/null || limited sync; }

# The state file. known is its line, or absent.
load() {
  known=absent
  file=$DATA/.tnwks-share-move/$agent/sandbox
  if [ -e "$file" ] || [ -L "$file" ]; then
    known=unreadable
    line=$(cat "$file" 2> /dev/null) || hold state-file
    [ "$(printf '%s\n' "$line" | grep -c '')" = 1 ] || hold state-file
    printf '%s\n' "$line" | grep -Eqx '(proved|failed) [A-Za-z0-9_-]+|resetting [A-Za-z0-9_-]+ (absent|held)' || hold state-file
    known=$line
  fi
}
save() {
  # Made new (set -C), so nothing at that name is written through.
  { rm -f "$file.partial" && (set -C && printf '%s\n' "$1" > "$file.partial") && flush "$file.partial" && mv -T "$file.partial" "$file" && flush "${file%/*}"; } ||
    stop state-write
  known=$1
}
# holds: the sandbox that is there can hold work.
holds() {
  case "$known" in
    absent) return 1 ;;
    resetting*) [ "$known" = "resetting $id held" ] ;;
    *) return 0 ;;
  esac
}
# make WHY: deletes the sandbox when there is one, and creates it.
make() {
  case "$known" in
    resetting*) ;;
    absent) save "resetting $id absent" ;;
    *) save "resetting $id held" ;;
  esac
  in_time "reset agent=$agent name=$name"
  say "result=resetting why=$1 id=$id"
  upto 420 sh "$RESET" reset "$name" || stop reset
}
reset() {
  [ "$resets" = 0 ] || stop "no-second-reset why=$1"
  resets=1
  make "$1"
}
# ready: 0 when the sandbox is Ready or gone, 1 when it is neither in time.
ready() {
  until=
  starts=0
  while :; do
    look
    # The limit begins with the first answer: a slow sandbox gateway must not
    # lead to a reset with no start tried.
    [ -n "$until" ] || until=$(($(now) + READY))
    case "$found:$phase" in
      absent:* | *:Ready) return 0 ;;
      *:Provisioning | *:Starting | *:Stopping | *:Suspending | *:Deleting) ;;
      *)
        # A start waits by itself, so it gets only what is left of the limit.
        rest_of_limit=$((until - $(now)))
        if [ "$starts" -lt 3 ] && [ "$rest_of_limit" -gt 0 ]; then
          starts=$((starts + 1))
          say "result=starting phase=$phase"
          upto "$rest_of_limit" openshell --gateway-endpoint "$endpoint" sandbox start "$name" > /dev/null 2>&1 || true
          continue
        fi
        ;;
    esac
    [ "$(now)" -lt "$until" ] || return 1
    rest
  done
}
random() { od -An -N "$1" -tx1 /dev/urandom | tr -d ' \n'; }
# prove: sets answer to pass, wrong or none.
prove() {
  in_time "proof agent=$agent name=$name"
  word=$(random 32)
  probe=.tnwks-share-proof-$(random 8)
  [ "${#word}:${#probe}" = 64:35 ] || stop proof-word
  rm -f "$share"/.tnwks-share-proof-* || stop proof-write
  { (umask 022 && set -C && printf '%s\n' "$word" > "$share/$probe") && flush "$share/$probe"; } || stop proof-write
  for _ in 1 2 3; do
    rc=0
    # No login shell: a file of the agent can not answer for the share.
    got=$(os sandbox exec --name "$name" --timeout 30 --no-tty --no-login-shell -- cat "/sandbox/$probe" 2> "$work/error") || rc=$?
    answer=pass
    [ "$rc" != 0 ] || [ "$got" != "$word" ] || break
    answer=none
    # Only cat itself names the file and says that it is not there.
    if [ "$rc" = 0 ] || printf '%s\n' "$got" | cat - "$work/error" | grep -F "$probe" | grep -q 'No such file'; then answer=wrong; fi
    rest
  done
  rm -f "$share/$probe" || stop proof-write
}

# secure: one agent, up to a proved sandbox of the current image.
secure() {
  resets=0
  creates=0
  while :; do
    look
    load
    if [ "$found" = absent ]; then
      [ "$creates" -lt 2 ] || stop gone-after-its-create
      creates=$((creates + 1))
      make no-sandbox
      continue
    fi
    if [ "$known" = absent ] && [ "$found" = other ]; then
      reset first-move
      continue
    fi
    if [ "$phase" != Ready ]; then
      if ready; then continue; fi
      if ! holds || [ "$known" = "proved $id" ] || [ "$known" = "resetting $id held" ]; then
        reset not-ready
        continue
      fi
      hold not-ready
    fi
    prove
    case "$answer" in
      pass)
        [ "$known" = "proved $id" ] || save "proved $id"
        [ "$found" = other ] || return 0
        reset other-image-or-policy
        ;;
      wrong)
        if holds; then
          save "failed $id"
          hold not-on-its-share
        fi
        reset not-on-its-share
        ;;
      *)
        if holds; then hold no-answer; fi
        reset no-answer
        ;;
    esac
  done
}

each() {
  for pair in $SANDBOXES; do
    agent=${pair%%=*}
    name=${pair#*=}
    share=$MOUNTED/workspace-$agent
    known=not-read
    "$1"
  done
}
begin() {
  # The last mount at the path is the one that counts. Its source must be the
  # export of this agent (GUARD_EXPORTS, the same words as copy-in has): the
  # proof can not see a wrong export that the sandbox has too.
  mounted=$(awk -v m="$share" '$2 == m { s = ($3 ~ /^nfs/) ? $1 : "" } END { print s }' "$MOUNTS") || stop share-not-mounted
  [ -n "$mounted" ] || stop share-not-mounted
  wanted=
  for one in ${GUARD_EXPORTS:-}; do [ "${one%%=*}" != "$agent" ] || wanted=${one#*=}; done
  [ -n "$wanted" ] || stop no-export
  [ "$mounted" = "$wanted" ] || stop share-of-another-export
  [ -e "$DATA/.tnwks-share-move/$agent/done" ] || stop copy-not-done
}
finish() {
  look
  load
  [ "$found:$phase:$known" = "proved:Ready:proved $id" ] || stop changed-since-its-proof
  say "result=proved id=$id"
  count=$((count + 1))
}
count=0
each begin
each secure
# All of them again, as the first one was proved some time ago.
each finish
# The record goes last, and it must be gone for good before the gateway starts:
# with it the next start copies again and forgets the states.
in_time "record"
{ rm -f "$RECORD" && flush "$DATA"; } || fail "record"
echo "sandbox-guard result=ok mode=remote proved=$count"
