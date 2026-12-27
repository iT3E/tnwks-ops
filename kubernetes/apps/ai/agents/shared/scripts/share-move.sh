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

# The in place case, for the household (three agents in one gateway).
#
# Usage: share-move.sh in-place SPEC...   copy the old workspace of each agent
#                                         into the root of its share
# SPEC is AGENT=SERVER:/EXPORT. The share of an agent is mounted at
# SHARES/AGENT, its old workspace is STATE/workspace-AGENT. RECORDS is the root
# of the state volume, out of each workspace, so no agent can write there:
#   .tnwks-mirror-start         the last start in mode mirror; the guard of
#                               that mode (sandbox-guard.sh) writes it
#   .tnwks-share-move/AGENT/copy   the kept list of what the copy took: "f PATH"
#                               a file, "d PATH" a folder that the copy made
#                          /notes  each file that was on the share before
#                          /base   the checksum of each file at the last copy
#                          /done   the copy of this agent is whole
#                          /sandbox   what the guard of mode remote knows about
#                               the sandbox; a new copy removes it
#
# in-place copies only when the mirror record is there. With no record it skips
# when each agent is done, and stops when one is not: then the guard never ran
# in mode mirror. The guard of mode remote removes the record, after each
# sandbox is proved to be on its share. The marker .tnwks-workspace-moved on
# the share is only for information: an agent can delete it.
#
# A share holds notes, and they stay: nothing here changes, moves or deletes
# one. The clash check of every agent comes first; one clash of one agent stops
# the step before it writes. Then the lists of every agent, each whole, and
# then the first copy. So a path on the notes list is a clash at any rerun, and
# one on the copy list, or in a folder that the copy made, never is. A folder
# in both places takes the files of the workspace. .git in the root of the
# workspace is not copied. Each file goes to .tnwks-copy-in on the share, is
# compared, and is then renamed to its place.
#
# A second switch (after a way back, or after a plain revert) finds the files
# of the first one on the share. The base says which side changed: a file that
# changed in the workspace is newer, goes to the share, and the one it replaces
# is kept in STATE/.tnwks-replaced/AGENT-TIME-XXXXXX, a new folder for each
# run; a file that did not change leaves the one of the share alone. Before that copy the lists take the new
# paths of both sides.
#
# A way back that began must end first (share-back.sh): until then the step
# stops, as the old workspace is part old and part new.
usage() {
  echo "usage: share-move.sh in-place AGENT=SERVER:/EXPORT..." >&2
  exit 2
}
note() { echo "share-move: $step agent=$agent $*"; }
bad() {
  echo "share-move: $step agent=$agent result=failed reason=$1" >&2
  failed=1
}
die() {
  bad "$1"
  exit 1
}
there() { [ -e "$1" ] || [ -L "$1" ]; }
same() { diff -q --no-dereference "$1" "$2" > /dev/null 2>&1; }
# put FILE: standard input to FILE, whole or not at all.
put() {
  cat > "$1.partial" || return 1
  sync
  mv -T -f "$1.partial" "$1" || return 1
  sync
}
mounted() {
  awk -v m="$share" -v e="$export" '$1 == e && $2 == m && $3 ~ /^nfs/ { f = 1 } END { exit !f }' "$MOUNTS"
}
# "<kind> <path>" of each path in the folder $1; .git and .tnwks-* in its root
# and the sentinel of OpenShell are left out.
walk() {
  find "$1" -mindepth 1 \( -path "$1/.git" -o -path "$1/.tnwks-*" -o -path "$1/.openshell-initialized*" \) -prune \
    -o -printf '%y %P\n'
}
# "<checksum> <path>" of each file and link of the folder $1 whose path is on
# standard input. A link counts with its target; no link is followed.
sums() (
  cd "$1" || exit 1
  while IFS= read -r path; do
    if [ -L "./$path" ]; then
      sum=$(readlink "./$path" | sha256sum) || exit 1
      printf 'link-%s %s\n' "${sum%% *}" "$path"
    else
      sum=$(sha256sum < "./$path") || exit 1
      printf '%s %s\n' "${sum%% *}" "$path"
    fi
  done
)
# base FILE: the checksums of the workspace to FILE, sorted.
base() {
  walk "$workspace" > "$tmp/ws" || return 1
  sed -n 's/^[fl] //p' "$tmp/ws" | sums "$workspace" > "$tmp/sums" || return 1
  LC_ALL=C sort "$tmp/sums" > "$1"
}
# keep PATH: a new folder for the kept files of this run, and the folder of PATH
# in it. Each run has its own, so no kept file is ever written over.
keep() {
  if [ -z "$kept" ]; then
    mkdir -p "$STATE/.tnwks-replaced" || die keep
    kept=$(mktemp -d "$STATE/.tnwks-replaced/$agent-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX") || die keep
  fi
  case "$1" in */*) mkdir -p "$kept/${1%/*}" || die keep ;; esac
}
spec() {
  printf '%s\n' "$1" | grep -Eqx '[a-z][a-z0-9-]*=[^=[:space:]]+:/[^=[:space:]]+' || usage
  agent=${1%%=*}
  export=${1#*=}
  share=$SHARES/$agent
  workspace=$STATE/workspace-$agent
  lists=$RECORDS/.tnwks-share-move/$agent
}
# The checks of one agent. It writes nothing on the share or the state volume.
# todo.AGENT: "dir PATH", "new PATH" and "replace PATH".
ip_check() {
  mounted || { bad no-mount; return 0; }
  ls -A "$share" > /dev/null || { bad unreadable; return 0; }
  [ -w "$share" ] || { bad not-writable; return 0; }
  if [ -e "$lists/backing" ]; then bad way-back-not-finished; return 0; fi
  if [ ! -d "$workspace" ] || [ -L "$workspace" ] || ! ls -A "$workspace" > /dev/null; then
    bad unreadable-workspace
    return 0
  fi
  if ls -A "$workspace" | grep -Eq '^(\.tnwks-|\.openshell-initialized)'; then bad reserved-name; return 0; fi
  odd=$(find "$workspace" -mindepth 1 -path "$workspace/.git" -prune -o \( -name '*
*' -o -name '*\\*' \) -print) || { bad unreadable-workspace; return 0; }
  [ -z "$odd" ] || { bad name-with-a-newline-or-backslash; return 0; }
  walk "$workspace" > "$tmp/ws" || { bad unreadable-workspace; return 0; }
  if grep -q '^[^fdl]' "$tmp/ws"; then bad special-file; return 0; fi
  base "$tmp/base.$agent" || { bad unreadable-workspace; return 0; }
  walk "$share" > "$tmp/share" || { bad unreadable; return 0; }
  for list in copy notes base; do
    : > "$tmp/$list"
    if [ -e "$lists/$list" ]; then cat "$lists/$list" > "$tmp/$list" || { bad unreadable-list; return 0; }; fi
  done
  awk '
    function in_one_of(path, set) {
      while (match(path, /\/[^\/]*$/)) {
        path = substr(path, 1, RSTART - 1)
        if (path in set) return 1
      }
      return 0
    }
    f == 1 { copied[substr($0, 3)] = 1; if (/^d /) made[substr($0, 3)] = 1; print "copy " $0; next }
    f == 2 { noted[$0] = 1; print "note " $0; next }
    { kind = substr($0, 1, 1); path = substr($0, 3) }
    f == 3 {
      type[path] = kind
      if (kind != "d" && !(path in noted) && !(path in copied) && !in_one_of(path, made)) {
        noted[path] = 1
        print "note " path
      }
      next
    }
    in_one_of(path, clash) { next }
    !(path in type) {
      if (!(path in copied) && !in_one_of(path, made)) {
        print "copy " substr("fd", 1 + (kind == "d"), 1) " " path
        if (kind == "d") made[path] = 1
      }
      if (kind == "d") print "dir " path
      else print "new " path
      next
    }
    kind == "d" && type[path] == "d" { next }
    kind == "d" || type[path] == "d" || (path in noted) { clash[path] = 1; print "clash " path; next }
    { print "both " path }' \
    f=1 "$tmp/copy" f=2 "$tmp/notes" f=3 "$tmp/share" f=4 "$tmp/ws" > "$tmp/plan"
  sed -n 's/^copy //p' "$tmp/plan" > "$tmp/copy.$agent"
  sed -n 's/^note //p' "$tmp/plan" > "$tmp/notes.$agent"
  sed -n 's/^clash //p' "$tmp/plan" > "$tmp/clashes"
  while IFS= read -r path; do note "clash $path"; done < "$tmp/clashes"
  if [ -s "$tmp/clashes" ]; then bad clash; return 0; fi
  sed -n 's/^both //p' "$tmp/plan" | sums "$share" > "$tmp/there" || { bad unreadable; return 0; }
  # A file that did not change since the last copy is not newer than the share.
  awk '
    { path = substr($0, index($0, " ") + 1) }
    f == 1 { base[path] = $1; next }
    f == 2 { now[path] = $1; next }
    f == 3 { there[path] = $1; next }
    $1 == "dir" { print; next }
    $1 != "new" && $1 != "both" { next }
    (path in base) && base[path] == now[path] { next }
    $1 == "new" { print; next }
    there[path] != now[path] { print "replace " path }' \
    f=1 "$tmp/base" f=2 "$tmp/base.$agent" f=3 "$tmp/there" f=4 "$tmp/plan" > "$tmp/todo.$agent"
  need=$(du -sk "$workspace") || { bad unreadable-workspace; return 0; }
  free=$(df -Pk "$share" | awk 'NR == 2 { print $4 }')
  [ "${need%%[[:space:]]*}" -lt "${free:-0}" ] || bad no-space
}

ip_lists() {
  mkdir -p "$lists" || die list
  put "$lists/notes" < "$tmp/notes.$agent" || die list
  put "$lists/copy" < "$tmp/copy.$agent" || die list
}

ip_copy() {
  part=$share/.tnwks-copy-in
  kept=
  while IFS= read -r line; do
    todo=${line%% *}
    path=${line#* }
    if [ "$todo" = dir ]; then
      if [ ! -d "$share/$path" ]; then
        mkdir -p "$share/$path" || die copy
        chmod --reference="$workspace/$path" "$share/$path" || die copy
      fi
      continue
    fi
    if [ "$todo" = replace ]; then
      keep "$path"
      cp -P --preserve=mode,timestamps -- "$share/$path" "$kept/$path.partial" || die keep
      same "$share/$path" "$kept/$path.partial" || die keep
      mv -T -n -- "$kept/$path.partial" "$kept/$path" || die keep
      sync
    fi
    rm -f "$part" || die copy
    cp -P --preserve=mode,timestamps -- "$workspace/$path" "$part" || die copy
    same "$workspace/$path" "$part" || die copy-differs
    if [ "$todo" = new ]; then
      mv -T -n -- "$part" "$share/$path" || true
      # Somebody made this path after the check.
      if there "$part"; then die clash; fi
    else
      mv -T -f -- "$part" "$share/$path" || die copy
    fi
  done < "$tmp/todo.$agent"
  rm -f "$part" || die copy
  printf 'initialized' | put "$share/.openshell-initialized" || die copy
  date -u "+%Y-%m-%dT%H:%M:%SZ $agent, for information only" | put "$share/.tnwks-workspace-moved" || die copy
  put "$lists/base" < "$tmp/base.$agent" || die list
  rm -f "$lists/back"
  date -u +%Y-%m-%dT%H:%M:%SZ | put "$lists/done" || die list
  note "result=ok new=$(grep -c '^new ' "$tmp/todo.$agent" || true) replaced=$(grep -c '^replace ' "$tmp/todo.$agent" || true)"
}

case "${1:-}" in
  in-place)
    step=$1
    shift
    [ "$#" -gt 0 ] || usage
    SHARES=${SHARES:?not set}
    STATE=${STATE:?not set}
    RECORDS=${RECORDS:?not set}
    MOUNTS=${MOUNTS:-/proc/mounts}
    MIRROR=$RECORDS/.tnwks-mirror-start
    failed=0
    for s in "$@"; do spec "$s"; done
    if [ ! -e "$MIRROR" ]; then
      for s in "$@"; do
        spec "$s"
        if [ -e "$lists/done" ]; then note "result=skipped reason=done"; else bad no-mirror-record-and-not-done; fi
      done
      exit "$failed"
    fi
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    for s in "$@"; do spec "$s"; ip_check; done
    [ "$failed" = 0 ] || exit 1
    # The done files and the states of the sandboxes go first, while the mirror
    # record is there: after a stop the way back skips each agent whose new copy
    # did not end, and the guard may make each sandbox again.
    for s in "$@"; do spec "$s"; rm -f "$lists/done" "$lists/sandbox"; done
    sync
    for s in "$@"; do spec "$s"; ip_lists; done
    for s in "$@"; do spec "$s"; ip_copy; done
    exit 0
    ;;
esac

# The case of infra, from here on.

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
