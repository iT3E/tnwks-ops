#!/bin/sh
# share-back: the init step copy-back of the way back of an agent from its
# share (tnwks-coe effort 0017, task 5.2; Design Doc section 9, the way back
# for one agent, step 2, and the way back for infra, without infra).
#
# Usage: share-back.sh copy-back
#
# It copies the share (SHARE, mounted read only) into the old host workspace
# (WORKSPACE) on agent-state, so mode mirror starts with the current files. A
# file of the share replaces the file of the same path; a file that is only in
# the old workspace stays. The marks of the move (.tnwks-workspace-moved,
# .tnwks-copy-in, .openshell-initialized) are not copied.
#
# It runs once: it skips when its marker DONE is on agent-state. It first
# checks that SHARE is the NFS mount of EXPORT (server:/path in MOUNTS,
# /proc/mounts by default) and lists it. A share that is not mounted or can
# not be read fails the step, and the start of the pod stops. A share with no
# marker of the move (phase 3 never finished) holds nothing newer than the old
# workspace: the step writes DONE and copies nothing. It checks that
# agent-state has room for the share before it copies.
set -eu

SHARE=${SHARE:?not set}
EXPORT=${EXPORT:?not set}
WORKSPACE=${WORKSPACE:?not set}
DONE=${DONE:?not set}
MOUNTS=${MOUNTS:-/proc/mounts}
MOVED=.tnwks-workspace-moved

if [ "$#" -ne 1 ] || [ "$1" != copy-back ]; then
  echo "usage: share-back.sh copy-back" >&2
  exit 2
fi
say() { echo "share-back: copy-back $*"; }
fail() {
  echo "share-back: copy-back result=failed reason=$1" >&2
  exit 1
}

if [ -e "$DONE" ]; then
  say "result=skipped reason=marker"
  exit 0
fi
awk -v m="$SHARE" -v e="$EXPORT" '$1 == e && $2 == m && $3 ~ /^nfs/ { f = 1 } END { exit !f }' "$MOUNTS" ||
  fail no-mount
list=$(ls -A "$SHARE") || fail unreadable
if ! printf '%s\n' "$list" | grep -Fqx "$MOVED"; then
  date -u "+%Y-%m-%dT%H:%M:%SZ not-moved" > "$DONE.partial"
  mv "$DONE.partial" "$DONE"
  say "result=skipped reason=not-moved"
  exit 0
fi
need=$(du -sk "$SHARE") || fail unreadable
need=${need%%[[:space:]]*}
free=$(df -Pk "$(dirname "$DONE")") || fail no-space
free=$(printf '%s\n' "$free" | awk 'NR == 2 { print $4 }')
[ "$need" -lt "$free" ] || fail no-space
mkdir -p "$WORKSPACE"
find "$SHARE" -mindepth 1 -maxdepth 1 ! -name "$MOVED" ! -name .tnwks-copy-in ! -name .openshell-initialized \
  -exec cp -R -P -f --preserve=mode,timestamps -t "$WORKSPACE" {} + || fail copy
date -u "+%Y-%m-%dT%H:%M:%SZ copied" > "$DONE.partial"
mv "$DONE.partial" "$DONE"
say "result=ok files=$(find "$WORKSPACE" -type f | wc -l)"
