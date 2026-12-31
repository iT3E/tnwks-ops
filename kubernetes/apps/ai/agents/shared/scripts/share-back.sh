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
# What a copy replaces, and what the agent deleted after the move, goes to a
# new folder STATE/.tnwks-replaced/AGENT-TIME-XXXXXX of this run. The log names
# each such path. Nothing is deleted, and no kept file is written over: a path
# that is already there goes to one more new folder.
#
# The share wins, also when the old workspace changed after the move (the
# gateway ran in mode mirror with no way back): the log warns, and the kept
# folder has the newer files of the workspace.
#
# A link is copied as a link. Nothing is read, written or moved through one: a
# link in the way of a folder of the share goes to the kept folder.
#
# Order of the way back: first the guard of mode mirror (sandbox-guard.sh),
# which deletes each sandbox that is on a share and confirms it, then this
# step, then the gateway. The guard writes RECORDS/.tnwks-mirror-start; with
# no such file this step stops.
#
# Every agent is checked before the first write, on both sides: a name with a
# newline and a pipe, socket or device stop the step. The copy of an agent runs
# once: the file back beside the lists says that it is whole, and
# share-move.sh removes it at the next move. A stopped copy runs again, and
# share-move.sh starts no move before it ended (the file backing). An agent
# whose move never ended is skipped, as no gateway ran on its share.
#
# The side that is only read is checked for links once, before the first write,
# and not again right before each copy: a folder there that becomes a link in
# between is read through. Nothing writes there at that time, as the gateway
# and the sandboxes do not run. An accepted residual risk.
set -eu
export LC_ALL=C

usage() {
  echo "usage: share-back.sh in-place AGENT=SERVER:/EXPORT..." >&2
  exit 2
}
note() { printf 'share-back: in-place agent=%s %s\n' "$agent" "$*"; }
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
# put FILE: standard input to FILE, whole or not at all. An agent can make any
# name on its share, so what is at FILE.partial goes first and the file is made
# new (set -C): a link or a pipe at that name is never written through.
put() {
  rm -f "$1.partial" || return 1
  (set -C && cat > "$1.partial") || return 1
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
# Nothing goes through a link, on either side: clear_way ROOT PATH
# says that each folder on the way of PATH is a real folder of ROOT.
clear_way() (
  way=$1
  rest=$2
  while [ "$rest" != "${rest#*/}" ]; do
    way=$way/${rest%%/*}
    rest=${rest#*/}
    if [ -L "$way" ] || [ ! -d "$way" ]; then exit 1; fi
  done
)
# The folder modes. A folder that takes files must be open for this user, so a
# read only one gets its mode at the end. The list modes holds the modes from
# before the first change ("MODE PATH"), so a rerun knows them too. root is the
# side that takes the files.
wanted() {
  if [ -e "$modes" ] && cut -d ' ' -f 2- "$modes" | grep -Fqx -- "$2"; then return 0; fi
  { if [ -e "$modes" ]; then cat "$modes"; fi && printf '%s %s\n' "$1" "$2"; } | put "$modes" || die list
}
# open_parent PATH: the folder of PATH takes files.
open_parent() {
  case "$1" in */*) dir=${1%/*} ;; *) dir=. ;; esac
  if [ -w "$root/$dir" ] && [ -x "$root/$dir" ]; then return 0; fi
  mode=$(stat -c %a "$root/$dir") || die copy
  wanted "$mode" "$dir"
  chmod u+rwx "$root/$dir" || die copy
}
# new_folder FROM PATH: the folder PATH, with the mode of FROM.
new_folder() {
  open_parent "$2"
  mode=$(stat -c %a "$1") || die copy
  if [ $((0$mode & 0700)) -ne $((0700)) ]; then
    wanted "$mode" "$2"
    mode=700
  fi
  mkdir -m "$mode" "$root/$2" || die copy
}
set_modes() {
  [ -e "$modes" ] || return 0
  sort -r -k 2 "$modes" > "$tmp/modes" || die list
  while IFS= read -r line; do
    dir=${line#* }
    if clear_way "$root" "$dir" && [ -d "$root/$dir" ] && [ ! -L "$root/$dir" ]; then
      chmod "${line%% *}" "$root/$dir" || die copy
    fi
  done < "$tmp/modes"
  rm -f "$modes" || die list
}
# kilobytes ROOT: the size of the files whose paths are on standard input.
kilobytes() {
  sed 's|^|./|' | (cd "$1" && tr '\n' '\0' | xargs -0 -r stat -c %s --) | awk '{ n += int($1 / 1024) + 4 } END { print n + 0 }'
}
# free_names NAME...: a folder at a name that this step writes stops it here,
# before the first write, also at NAME.partial. A link, a pipe or a file there
# is removed later and never written through.
free_names() {
  for name in "$@"; do
    for name in "$name" "$name.partial"; do
      if [ -d "$name" ] && [ ! -L "$name" ]; then bad "folder-at-a-reserved-name path=$name"; return 1; fi
    done
  done
}
# own_folders NAME...: the folders of the scripts, when there, are real ones.
own_folders() {
  for name in "$@"; do
    if there "$name" && { [ -L "$name" ] || [ ! -d "$name" ]; }; then bad "no-folder-at-a-reserved-name path=$name"; return 1; fi
  done
}
# shown: the names on standard input, each with a NUL at its end, one on each
# line: a backslash as \\, a newline as \n, another control character as ?.
shown() { sed -z 's/\\/\\\\/g; s/\n/\\n/g' | tr '\001-\037\177' '?' | tr '\0' '\n'; }
# fit FOLDER NAME: only files, folders and links, and names that a list can
# hold. It names the first five others.
fit() {
  find "$1" -mindepth 1 \( -path "$1/.git" -o -path "$1/.tnwks-*" -o -path "$1/.openshell-initialized*" \) -prune \
    -o \( -name '*
*' -o ! \( -type f -o -type d -o -type l \) \) -printf '%y %P\0' > "$tmp/odd" || { bad "unreadable-$2"; return 1; }
  [ -s "$tmp/odd" ] || return 0
  shown < "$tmp/odd" > "$tmp/odd.lines"
  head -n 5 "$tmp/odd.lines" > "$tmp/odd"
  while IFS= read -r line; do note "refused on the $2: $line"; done < "$tmp/odd"
  if grep -q '^[^fdl]' "$tmp/odd.lines"; then bad special-file; else bad name-with-a-newline; fi
  return 1
}
spec() {
  printf '%s\n' "$1" | grep -Eqx '[a-z][a-z0-9-]*=[^=[:space:]]+:/[^=[:space:]]+' || usage
  agent=${1%%=*}
  export=${1#*=}
  share=$SHARES/$agent
  workspace=$STATE/workspace-$agent
  lists=$RECORDS/.tnwks-share-move/$agent
}
# plan.AGENT: "gone PATH" first, then "dir PATH", "file PATH" and "left PATH".
check() {
  own_folders "$STATE/.tnwks-replaced" "$RECORDS/.tnwks-share-move" "$lists" || return 0
  free_names "$STATE/.tnwks-back-$agent" "$lists/notes" "$lists/copy" "$lists/base" "$lists/done" \
    "$lists/modes-back" "$lists/back" "$lists/backing" "$lists/left" || return 0
  if [ ! -e "$lists/done" ]; then
    note "result=skipped reason=the-move-never-ended"
    return 0
  fi
  if [ -e "$lists/back" ]; then
    note "result=skipped reason=done"
    return 0
  fi
  mounted || { bad no-mount; return 0; }
  if [ ! -d "$workspace" ] || [ -L "$workspace" ]; then bad unreadable-workspace; return 0; fi
  fit "$share" share || return 0
  fit "$workspace" workspace || return 0
  walk "$share" > "$tmp/share" || { bad unreadable-share; return 0; }
  for list in copy notes base; do
    if [ ! -r "$lists/$list" ]; then bad unreadable-list; return 0; fi
  done
  walk "$workspace" > "$tmp/ws" || { bad unreadable-workspace; return 0; }
  sed -n 's/^[fl] //p' "$tmp/ws" | sums "$workspace" > "$tmp/now" || { bad unreadable-workspace; return 0; }
  if [ -e "$lists/backing" ]; then
    cat "$lists/backing" > "$tmp/newer.$agent" || { bad unreadable-list; return 0; }
  elif sort "$tmp/now" | cmp -s - "$lists/base"; then
    echo same > "$tmp/newer.$agent"
  else
    echo newer > "$tmp/newer.$agent"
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
    f=1 "$lists/copy" f=2 "$lists/notes" f=3 "$tmp/share" f=4 "$lists/base" > "$tmp/plan"
  { sed -n '/^gone /p' "$tmp/plan" && sed '/^gone /d' "$tmp/plan"; } > "$tmp/plan.$agent"
  # Each file is read once here, so one that can not be read stops the step
  # before the first write. Only a file that differs needs space.
  sed -n 's/^file //p' "$tmp/plan" | sums "$share" > "$tmp/there" || { bad unreadable-share; return 0; }
  awk '
    { path = substr($0, index($0, " ") + 1) }
    f == 1 { now[path] = $1; next }
    now[path] != $1 { print path }' f=1 "$tmp/now" f=2 "$tmp/there" > "$tmp/differ"
  need=$(kilobytes "$share" < "$tmp/differ") || { bad unreadable-share; return 0; }
  free=$(df -Pk "$STATE" | awk 'NR == 2 { print $4 }')
  [ "$need" -lt "${free:-0}" ] || bad no-space
  : > "$tmp/run.$agent"
}

# free_place PATH: PATH can go to the kept folder with nothing in its way.
free_place() (
  if there "$kept/$1"; then exit 1; fi
  way=$kept
  rest=$1
  while [ "$rest" != "${rest#*/}" ]; do
    way=$way/${rest%%/*}
    rest=${rest#*/}
    if there "$way" && { [ -L "$way" ] || [ ! -d "$way" ] || [ ! -w "$way" ]; }; then exit 1; fi
  done
)
# aside PATH: PATH out of the workspace, to a kept folder of this run.
aside() {
  clear_way "$workspace" "$1" || die link-in-the-way
  if [ -z "$kept" ] || ! free_place "$1"; then
    mkdir -p "$STATE/.tnwks-replaced" || die keep
    kept=$(mktemp -d "$STATE/.tnwks-replaced/$agent-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX") || die keep
  fi
  case "$1" in */*) mkdir -p "$kept/${1%/*}" || die keep ;; esac
  open_parent "$1"
  # A folder that moves must be open too.
  mode=
  if [ -d "$workspace/$1" ] && [ ! -L "$workspace/$1" ] && [ ! -w "$workspace/$1" ]; then
    mode=$(stat -c %a "$workspace/$1") || die keep
    chmod u+rwx "$workspace/$1" || die keep
  fi
  mv -T -n -- "$workspace/$1" "$kept/$1" || die keep
  if there "$workspace/$1"; then die keep; fi
  [ -z "$mode" ] || chmod "$mode" "$kept/$1" || die keep
  replaced=$((replaced + 1))
  note "kept in ${kept##*/}: $1"
}

# folder PATH: PATH is a folder in the workspace. A file or a link in its way
# goes aside.
folder() {
  walked=
  left=$1/
  while [ -n "$left" ]; do
    walked=$walked${left%%/*}
    left=${left#*/}
    if [ -L "$workspace/$walked" ] || { there "$workspace/$walked" && [ ! -d "$workspace/$walked" ]; }; then
      aside "$walked"
    fi
    [ -d "$workspace/$walked" ] || new_folder "$share/$walked" "$walked"
    walked=$walked/
  done
}

copy_back() {
  kept=
  root=$workspace
  modes=$lists/modes-back
  part=$STATE/.tnwks-back-$agent
  files=0
  replaced=0
  put "$lists/backing" < "$tmp/newer.$agent" || die list
  if [ "$(cat "$tmp/newer.$agent")" = newer ]; then
    note "WARNING the old workspace changed after the move. The files of the share take the place of its files." \
      "Each file named as kept below was newer or can be"
  fi
  sed -nE 's/^(dir|file) //p' "$tmp/plan.$agent" | grep -F '\' | tr '\n' '\0' | shown > "$tmp/odd.lines"
  while IFS= read -r line; do
    note "WARNING comes back, but the next move refuses a name with a backslash, so rename it before: $line"
  done < "$tmp/odd.lines"
  while IFS= read -r line; do
    todo=${line%% *}
    path=${line#* }
    case "$todo" in
      dir) folder "$path" ;;
      gone)
        # Behind a link is another folder, and a folder of this name is newer.
        if clear_way "$workspace" "$path" && there "$workspace/$path" &&
          { [ -L "$workspace/$path" ] || [ ! -d "$workspace/$path" ]; }; then
          aside "$path"
        fi
        ;;
      file)
        files=$((files + 1))
        case "$path" in */*) folder "${path%/*}" ;; esac
        if there "$workspace/$path" && same "$share/$path" "$workspace/$path"; then continue; fi
        rm -f "$part" || die copy
        cp -P --preserve=mode,timestamps -- "$share/$path" "$part" || die copy
        same "$share/$path" "$part" || die copy-differs
        if there "$workspace/$path"; then aside "$path"; fi
        open_parent "$path"
        mv -T -n -- "$part" "$workspace/$path" || die copy
        if there "$part"; then die copy; fi
        ;;
    esac
  done < "$tmp/plan.$agent"
  set_modes
  sed -n 's/^left //p' "$tmp/plan.$agent" | put "$lists/left" || die list
  # The base has the files that are now the same on both sides. A file of the
  # workspace only is not in it, so the next move takes it.
  sed -n 's/^file //p' "$tmp/plan.$agent" | sums "$workspace" > "$tmp/sums" || die unreadable-workspace
  sort "$tmp/sums" | put "$lists/base" || die list
  date -u +%Y-%m-%dT%H:%M:%SZ | put "$lists/back" || die list
  rm -f "$lists/backing" || die list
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
  # A stop after the file back leaves backing, and the copy is whole.
  if [ -e "$lists/back" ]; then rm -f "$lists/backing"; fi
  if [ -e "$tmp/run.$agent" ]; then copy_back; fi
done
