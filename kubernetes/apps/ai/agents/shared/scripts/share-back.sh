#!/bin/sh
# share-back: the way back of share-move.sh in-place (tnwks-coe effort 0017;
# the household). It copies the workspace files of each share back into the
# old workspace, so that the gateway can run in mode mirror again.
#
# Usage: share-back.sh in-place SPEC...
# SPEC, SHARES, STATE and RECORDS are those of share-move.sh in-place, which
# explains the lists in RECORDS/.tnwks-share-move/AGENT.
#
# It only reads the shares: it changes, moves and deletes nothing there, so no
# note can be lost. A workspace file is a path on the copy list, or one in a
# folder that the copy made. Any other path that came after the move can be a
# note: it stays on the share, the log gives the count, and the file left
# beside the lists names them.
#
# What a copy replaces, and what the agent deleted after the move, goes to
# STATE/.tnwks-replaced/AGENT-TIME-XXXXXX, a new folder for each run; nothing
# is deleted.
#
# Order of the way back: first the guard of mode mirror (sandbox-guard.sh),
# which deletes each sandbox that is on a share and confirms it, then this
# step, then the gateway. The guard writes RECORDS/.tnwks-mirror-start; with
# no such file this step stops.
#
# Every agent is checked before the first write. The copy of an agent runs
# once: the file back beside the lists says that it is whole, and
# share-move.sh removes it at the next move. A stopped copy runs again, and
# share-move.sh starts no move before it ended (the file backing). An
# agent whose move never ended is skipped, as no gateway ran on its share, and
# so is one whose old workspace changed after the move (the gateway ran in
# mode mirror with no way back): there the workspace is the newer one.
set -eu

usage() {
  echo "usage: share-back.sh in-place AGENT=SERVER:/EXPORT..." >&2
  exit 2
}
note() { echo "share-back: in-place agent=$agent $*"; }
bad() {
  echo "share-back: in-place agent=$agent result=failed reason=$1" >&2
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
# plan.AGENT: "dir PATH", "file PATH", "gone PATH" and "left PATH".
check() {
  if [ ! -e "$lists/done" ]; then
    note "result=skipped reason=the-move-never-ended"
    return 0
  fi
  if [ -e "$lists/back" ]; then
    note "result=skipped reason=done"
    return 0
  fi
  mounted || { bad no-mount; return 0; }
  walk "$share" > "$tmp/share" || { bad unreadable; return 0; }
  for list in copy notes base; do
    if [ ! -r "$lists/$list" ]; then bad unreadable-list; return 0; fi
  done
  if [ ! -d "$workspace" ] || [ -L "$workspace" ]; then bad unreadable-workspace; return 0; fi
  if [ ! -e "$lists/backing" ]; then
    base "$tmp/now" || { bad unreadable-workspace; return 0; }
    if ! cmp -s "$tmp/now" "$lists/base"; then
      note "result=skipped reason=the-old-workspace-is-newer"
      return 0
    fi
  fi
  awk '
    function in_one_of(path, set) {
      while (match(path, /\/[^\/]*$/)) {
        path = substr(path, 1, RSTART - 1)
        if (path in set) return 1
      }
      return 0
    }
    f == 1 { copied[substr($0, 3)] = 1; if (/^d /) made[substr($0, 3)] = 1; next }
    f == 2 { noted[$0] = 1; next }
    f == 3 {
      kind = substr($0, 1, 1)
      path = substr($0, 3)
      there[path] = 1
      if ((path in copied) || in_one_of(path, made)) {
        if (kind == "d") print "dir " path
        else print "file " path
      } else if (kind != "d" && !(path in noted)) print "left " path
      next
    }
    { path = substr($0, index($0, " ") + 1); if (!(path in there)) print "gone " path }' \
    f=1 "$lists/copy" f=2 "$lists/notes" f=3 "$tmp/share" f=4 "$lists/base" > "$tmp/plan.$agent"
  need=$(cd "$share" && sed -n 's/^file /.\//p' "$tmp/plan.$agent" | tr '\n' '\0' | xargs -0 -r stat -c %s |
    awk '{ n += $1 } END { printf "%d", n / 1024 + NR * 4 }') || { bad unreadable; return 0; }
  free=$(df -Pk "$STATE" | awk 'NR == 2 { print $4 }')
  [ "$need" -lt "${free:-0}" ] || bad no-space
  : > "$tmp/run.$agent"
}

# aside PATH: PATH out of the workspace, to the kept folder.
aside() {
  keep "$1"
  mv -T -- "$workspace/$1" "$kept/$1" || die keep
}

# folder PATH: PATH is a folder in the workspace. A file or a link in its way
# goes aside, so nothing is written through a link.
folder() {
  walked=
  rest=$1/
  while [ -n "$rest" ]; do
    walked=$walked${rest%%/*}
    rest=${rest#*/}
    if [ -L "$workspace/$walked" ] || { there "$workspace/$walked" && [ ! -d "$workspace/$walked" ]; }; then
      aside "$walked"
    fi
    if [ ! -d "$workspace/$walked" ]; then
      mkdir "$workspace/$walked" || die copy
      chmod --reference="$share/$walked" "$workspace/$walked" || die copy
    fi
    walked=$walked/
  done
}

copy_back() {
  kept=
  part=$STATE/.tnwks-back-$agent
  files=0
  replaced=0
  : | put "$lists/backing" || die list
  while IFS= read -r line; do
    todo=${line%% *}
    path=${line#* }
    case "$todo" in
      dir) folder "$path" ;;
      gone)
        if there "$workspace/$path"; then
          aside "$path"
          replaced=$((replaced + 1))
        fi
        ;;
      file)
        files=$((files + 1))
        if there "$workspace/$path" && same "$share/$path" "$workspace/$path"; then continue; fi
        case "$path" in */*) folder "${path%/*}" ;; esac
        rm -f "$part" || die copy
        cp -P --preserve=mode,timestamps -- "$share/$path" "$part" || die copy
        same "$share/$path" "$part" || die copy-differs
        if there "$workspace/$path"; then
          aside "$path"
          replaced=$((replaced + 1))
        fi
        mv -T -- "$part" "$workspace/$path" || die copy
        ;;
    esac
  done < "$tmp/plan.$agent"
  sed -n 's/^left //p' "$tmp/plan.$agent" | put "$lists/left" || die list
  base "$tmp/now" || die unreadable-workspace
  put "$lists/base" < "$tmp/now" || die list
  date -u +%Y-%m-%dT%H:%M:%SZ | put "$lists/back" || die list
  rm -f "$lists/backing"
  note "result=ok files=$files replaced=$replaced left-on-the-share=$(wc -l < "$lists/left")"
}

[ "$#" -ge 2 ] && [ "$1" = in-place ] || usage
shift
SHARES=${SHARES:?not set}
STATE=${STATE:?not set}
RECORDS=${RECORDS:?not set}
MOUNTS=${MOUNTS:-/proc/mounts}
failed=0
for s in "$@"; do spec "$s"; done
if [ ! -e "$RECORDS/.tnwks-mirror-start" ]; then
  echo "share-back: in-place result=failed reason=no-mirror-record: the guard of mode mirror did not run" >&2
  exit 1
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for s in "$@"; do spec "$s"; check; done
[ "$failed" = 0 ] || exit 1
for s in "$@"; do
  spec "$s"
  if [ -e "$tmp/run.$agent" ]; then copy_back; fi
done
