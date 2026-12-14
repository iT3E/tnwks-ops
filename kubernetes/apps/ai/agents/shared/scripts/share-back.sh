#!/bin/sh
# share-back: the init steps of the way back of infra from its share
# (tnwks-coe effort 0017, task 5.2; Design Doc section 9, and the marks on the
# share in section 4.1.3).
#
# Usage: share-back.sh copy-back   copy the share (SHARE) into the old host
#                                  workspace (WORKSPACE) on agent-state, then
#                                  remove the marks of the move from the share
#        share-back.sh reset       sandbox-reset.sh reset SANDBOX, once, and
#                                  only after copy-back copied
#
# copy-back copies only when the marker .tnwks-workspace-moved is on the
# share. A file of the share replaces the file of the same path; a file that
# is only in the old workspace stays, so a file deleted during phase 3 comes
# back. The marks are not copied. The order: the copy, then COPIED on
# agent-state, then the removal of .tnwks-copy-in and of the marker on the
# share, then DONE on agent-state last. A stop after COPIED finishes at the
# next start; a stop before it copies again. A share with no marker and no
# COPIED (phase 3 never finished, or never ran) is skipped and nothing is
# written, so a later start still runs the way back.
#
# reset runs only when DONE says that copy-back copied, and writes RESET_DONE
# on agent-state after the reset succeeded. With no such DONE it skips
# (reason=no-copy-back), and the sandbox is not touched.
#
# copy-back first checks that SHARE is the NFS mount of EXPORT (server:/path
# in MOUNTS, /proc/mounts by default) and lists it. A share that is not
# mounted or can not be read fails the step, and the start of the pod stops.
set -eu

MARKER=.tnwks-workspace-moved
MARK=.tnwks-copy-in
DONE=${DONE:?not set}
COPIED=$DONE.copied

usage() {
  echo "usage: share-back.sh copy-back|reset" >&2
  exit 2
}
[ "$#" -eq 1 ] || usage
step=$1
case "$step" in
  copy-back | reset) ;;
  *) usage ;;
esac
say() { echo "share-back: $step $*"; }
fail() {
  echo "share-back: $step result=failed reason=$1" >&2
  exit 1
}
# put FILE TEXT: write FILE whole, synced, or not at all.
put() {
  date -u "+%Y-%m-%dT%H:%M:%SZ $2" > "$1.partial"
  sync "$1.partial" 2> /dev/null || sync
  mv "$1.partial" "$1"
}

if [ "$step" = reset ]; then
  RESET_DONE=${RESET_DONE:?not set}
  SANDBOX=${SANDBOX:?not set}
  if [ -e "$RESET_DONE" ]; then
    say "result=skipped reason=marker"
    exit 0
  fi
  if [ ! -e "$DONE" ] || ! grep -q ' copied$' "$DONE"; then
    say "result=skipped reason=no-copy-back"
    exit 0
  fi
  sh "${RESET_SCRIPT:-/scripts/sandbox-reset.sh}" reset "$SANDBOX" || fail sandbox-reset
  put "$RESET_DONE" "reset $SANDBOX"
  say "result=ok sandbox=$SANDBOX"
  exit 0
fi

SHARE=${SHARE:?not set}
EXPORT=${EXPORT:?not set}
WORKSPACE=${WORKSPACE:?not set}
MOUNTS=${MOUNTS:-/proc/mounts}
if [ -e "$DONE" ]; then
  say "result=skipped reason=marker"
  exit 0
fi
awk -v m="$SHARE" -v e="$EXPORT" '$1 == e && $2 == m && $3 ~ /^nfs/ { f = 1 } END { exit !f }' "$MOUNTS" ||
  fail no-mount
list=$(ls -A "$SHARE") || fail unreadable
has() { printf '%s\n' "$list" | grep -Fqx "$1"; }
if ! has "$MARKER"; then
  if [ -e "$COPIED" ]; then
    # A stop after the copy and the removal of the marker: finish.
    rm -f "$SHARE/$MARK"
    put "$DONE" copied
    rm -f "$COPIED"
    say "result=ok reason=finished"
    exit 0
  fi
  say "result=skipped reason=not-moved"
  exit 0
fi
need=$(du -sk "$SHARE") || fail unreadable
need=${need%%[[:space:]]*}
free=$(df -Pk "$(dirname "$DONE")") || fail no-space
free=$(printf '%s\n' "$free" | awk 'NR == 2 { print $4 }')
[ "$need" -lt "$free" ] || fail no-space
mkdir -p "$WORKSPACE"
find "$SHARE" -mindepth 1 -maxdepth 1 ! -name "$MARKER" ! -name "$MARK" ! -name .openshell-initialized \
  -exec cp -R -P -f --preserve=mode,timestamps -t "$WORKSPACE" {} + || fail copy
put "$COPIED" copied
rm -f "$SHARE/$MARK"
rm -f "$SHARE/$MARKER"
sync "$SHARE" 2> /dev/null || sync
put "$DONE" copied
rm -f "$COPIED"
say "result=ok files=$(find "$WORKSPACE" -type f | wc -l) removed=$MARKER"
