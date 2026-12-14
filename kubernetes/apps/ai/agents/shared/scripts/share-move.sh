#!/bin/sh
# share-move: the two init steps of the move of an agent onto its share
# (tnwks-coe effort 0017, phase 3; Design Doc sections 4.1.3 and 4.1.6, R16
# of the owner).
#
# Usage: share-move.sh copy-in   merge the vault tree (VAULT) and the host
#                                workspace (WORKSPACE) into the root of the
#                                share (SHARE), and write the OpenShell
#                                sentinel .openshell-initialized
#        share-move.sh reset     sandbox-reset.sh reset SANDBOX, then write
#                                the marker of the move
#
# Both run once: each skips when the marker .tnwks-workspace-moved is in the
# root of the share, and reset writes it only after copy-in and the reset
# succeeded. Each first checks that SHARE is the NFS mount of EXPORT
# (server:/path in MOUNTS, /proc/mounts by default) and lists its root. A
# missing mount or a failed list fails the step, and the start of the pod
# stops: a share that can not be read never counts as a share with no marker.
#
# copy-in writes its own mark .tnwks-copy-in first. It copies only into an
# empty share, or into one with that mark (a run that stopped before the
# reset, which it copies again); any other content stops it (share-not-empty).
# reset writes the marker, syncs it to the server, and only then removes the
# mark. A start that finds the marker removes a stray mark (a stop between the
# two writes). The way back (task 5.2, share-back.sh) removes both.
# A name in the root of both the vault and the workspace is a clash: it lists
# each one and stops before it writes, and the owner picks.
set -eu

SHARE=${SHARE:?not set}
EXPORT=${EXPORT:?not set}
MOUNTS=${MOUNTS:-/proc/mounts}
MARKER=.tnwks-workspace-moved
MARK=.tnwks-copy-in
SENTINEL=.openshell-initialized

step=${1:-}
case "$step" in
  copy-in | reset) ;;
  *)
    echo "usage: share-move.sh copy-in|reset" >&2
    exit 2
    ;;
esac
say() { echo "share-move: $step $*"; }
fail() {
  echo "share-move: $step result=failed reason=$1" >&2
  exit 1
}

awk -v m="$SHARE" -v e="$EXPORT" '$1 == e && $2 == m && $3 ~ /^nfs/ { f = 1 } END { exit !f }' "$MOUNTS" ||
  fail no-mount
list=$(ls -A "$SHARE") || fail unreadable
has() { printf '%s\n' "$list" | grep -Fqx "$1"; }
if has "$MARKER"; then
  if has "$MARK"; then
    rm -f "$SHARE/$MARK"
    say "removed=$MARK"
  fi
  say "result=skipped reason=marker"
  exit 0
fi

if [ "$step" = copy-in ]; then
  VAULT=${VAULT:?not set}
  WORKSPACE=${WORKSPACE:?not set}
  if [ -n "$list" ] && ! has "$MARK"; then
    fail share-not-empty
  fi
  vault=$(ls -A "$VAULT") || fail unreadable-vault
  workspace=$(ls -A "$WORKSPACE") || fail unreadable-workspace
  names=$(printf '%s\n%s\n' "$vault" "$workspace" | grep -v '^$' || true)
  reserved=$(printf '%s\n' "$names" | grep -Fx -e "$MARKER" -e "$MARK" -e "$SENTINEL" || true)
  [ -z "$reserved" ] || fail reserved-name
  clashes=$(printf '%s\n' "$names" | sort | uniq -d)
  if [ -n "$clashes" ]; then
    printf '%s\n' "$clashes" | sed 's/^/share-move: copy-in clash /'
    fail clash
  fi
  : > "$SHARE/$MARK"
  cp -R -P -f --preserve=mode,timestamps "$VAULT/." "$SHARE/"
  cp -R -P -f --preserve=mode,timestamps "$WORKSPACE/." "$SHARE/"
  printf 'initialized' > "$SHARE/$SENTINEL"
  say "result=ok files=$(find "$SHARE" -type f | wc -l)"
  exit 0
fi

has "$MARK" && has "$SENTINEL" || fail no-copy-in
SANDBOX=${SANDBOX:?not set}
sh "${RESET_SCRIPT:-/scripts/sandbox-reset.sh}" reset "$SANDBOX" || fail sandbox-reset
date -u "+%Y-%m-%dT%H:%M:%SZ $SANDBOX" > "$SHARE/$MARKER.partial"
sync "$SHARE/$MARKER.partial" 2> /dev/null || sync
mv "$SHARE/$MARKER.partial" "$SHARE/$MARKER"
sync "$SHARE" 2> /dev/null || sync
# The mark goes only after the marker is on the server; a stop before this
# line leaves a stray mark, which the next start removes.
rm -f "$SHARE/$MARK"
say "result=ok sandbox=$SANDBOX"
