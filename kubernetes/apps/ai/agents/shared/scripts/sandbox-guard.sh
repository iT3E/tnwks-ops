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
# Mode remote: not in this version. It stops the start, and the change that
# sets mode remote brings its part of the guard.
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
# (exit 1), and the kubelet runs the guard again. It gives the sandbox gateway
# about 5 minutes to answer.
#
# Environment: OPENCLAW_CONFIG_PATH; GUARD_SANDBOXES, "<agent>=<sandbox>"
# split by spaces. DATA is for the tests.
set -eu

CONFIG=${OPENCLAW_CONFIG_PATH:?not set}
SANDBOXES=${GUARD_SANDBOXES:?not set}
DATA=${DATA:-/home/node/data}
RECORD=$DATA/.tnwks-mirror-start

fail() {
  echo "sandbox-guard result=failed reason=$*" >&2
  exit 1
}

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
  console.log([c.mode, c.from, c.gatewayEndpoint, "v1:" + sha(JSON.stringify(ids))].join("\n"));
' "$CONFIG" > "$work/config" 2> "$work/error" || fail "config"
{ read -r mode && read -r from && read -r endpoint && read -r proof; } < "$work/config" || fail "config"

for pair in $SANDBOXES; do
  printf '%s\n' "$pair" | grep -Eqx '[a-z]+=oc-[0-9a-z]{16}' || fail "bad-pair"
done
case "$mode" in
  mirror) ;;
  remote) fail "mode-remote-not-supported" ;;
  *) fail "mode-unknown" ;;
esac
case "$from" in
  *tnwks-sandbox-image*) fail "image-of-mode-remote-in-mode-mirror" ;;
esac

# 1. The sandboxes. state NAME sets found to proved, other, absent or failed.
os() { timeout 60 openshell --gateway-endpoint "$endpoint" "$@"; }
state() {
  if os sandbox get "$1" --output json > "$work/out" 2> "$work/error"; then
    found=$(node -e '
      const s = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
      if (s.name !== process.argv[2]) throw new Error("name");
      const a = (s.annotations || {})["openclaw.ai/creation-source"];
      console.log(a === process.argv[3] ? "proved" : "other");
    ' "$work/out" "$1" "$proof" 2> /dev/null) || found=failed
  elif grep -qi 'sandbox not found' "$work/error"; then
    found=absent
  else
    found=failed
  fi
}

for pair in $SANDBOXES; do
  agent=${pair%%=*}
  name=${pair#*=}
  for _ in $(seq 1 150); do
    state "$name"
    [ "$found" = failed ] || break
    sleep 2
  done
  case "$found" in
    proved) echo "sandbox-guard agent=$agent name=$name result=kept" ;;
    absent) echo "sandbox-guard agent=$agent name=$name result=absent" ;;
    failed) fail "read agent=$agent name=$name" ;;
    other)
      echo "sandbox-guard agent=$agent name=$name result=deleting reason=image-not-proved"
      os sandbox delete "$name" > /dev/null 2>&1 || fail "delete agent=$agent name=$name"
      for _ in $(seq 1 60); do
        state "$name"
        [ "$found" != absent ] || break
        sleep 2
      done
      [ "$found" = absent ] || fail "delete-not-confirmed agent=$agent name=$name"
      echo "sandbox-guard agent=$agent name=$name result=deleted"
      ;;
  esac
done

# 2. The record of this start, whole or not there.
date -u +%Y-%m-%dT%H:%M:%SZ > "$RECORD.partial" || fail "record"
sync "$RECORD.partial" 2> /dev/null || sync
mv -T "$RECORD.partial" "$RECORD" || fail "record"

# 3. The runbook looks for this line: do not change it.
echo "sandbox-guard result=ok mode=mirror other-image-sandboxes=0"
