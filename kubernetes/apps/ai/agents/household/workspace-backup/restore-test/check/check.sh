# The check of the restore test of the household notes, for one agent
# (AGENT). It is the script of ../../../../infra/workspace-backup/restore-test/check/job.yaml
# with seven changes: the name of the snapshot holds the agent, the exit code
# tells the kind of failure, nothing goes to stderr, a run in which every
# file changed is no pass, a share that drops out during the check, even for a
# moment, is no pass, names are bytes (LC_ALL=C), and a run that compared too
# little is no pass. observability/tests/test_workspace_restore_test.py
# holds the two together: change both.
#
# Exit codes: 0 pass; 10 the restore is not the share, or is empty, or no
# file was compared; 11 the check could not run or finish, or the share dropped
# out; 12 only entries below a folder that changed after the snapshot are
# missing, so run the test again on the next nightly snapshot; 13 no fault
# found, but too little compared, so run the test again on a newer snapshot,
# soon after the nightly run.
# Any other code is a crash of the script or of the pod.
set -eu
# Bytes, not characters: a file name can be no valid UTF-8.
export LC_ALL=C
R=/restored
L=/live
W=/work
# No message of a command: one could name a file. The exit code and the
# lines of this script tell the result.
exec 2>/dev/null
fail() { echo "workspace-restore-check result=failed reason=$1 agent=$AGENT"; exit 11; }
d=${SNAPSHOT#workspace-"$AGENT"-}
[ "$d" != "$SNAPSHOT" ] || fail snapshot-name
case "$d" in
  [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]) ;;
  *) fail snapshot-name ;;
esac
at=$(date -u -d "$(echo "$d" | sed -E 's/^(....)(..)(..)(..)(..)(..)$/\1-\2-\3 \4:\5:\6/')" +%s 2>/dev/null) \
  || fail snapshot-name
echo "workspace-restore-check snapshot=$SNAPSHOT at=$(date -u -d "@$at" +%Y-%m-%dT%H:%M:%SZ)"
test -d "$R" || fail no-restore
test -d "$L" || fail no-share
# The first write to $W, the empty list of the moved entries: printf, not
# ":", a special builtin, whose failed redirection ends the shell before
# "|| fail" runs.
printf '' > "$W/moved.in" || fail work-full

# Counts with -printf, one byte for each entry, not one line: a name may
# hold a newline. Each list written to $W ends in "|| fail work-full": a
# full memory volume stops the check with a line of its own, never in
# silence.
n() { find "$@" -printf x 2>/dev/null | wc -c; }
z() { tr -cd '\0' < "$1" | wc -c; }

# The restore: each file, by relative path. In $W (memory only, gone with
# the pod) the sorted list of "SHA-256 path", and the lists of the folders
# and of the links ("path//target": a path of find never holds //). Errors
# go to /dev/null: a message of find, sha256sum or sort would name a file.
cd "$R"
rf=$(n . -type f)
rn=$(n . -type f -name '*.md')
rb=$(find . -type f -printf '%s\n' 2>/dev/null | awk '{ s += $1 } END { printf "%d\n", s }')
ru=$(n . -mindepth 1 ! -type l \( ! -readable -o -type d ! -executable \))
{ find . -type f -print0 2>/dev/null | xargs -0 -r sha256sum -- 2>/dev/null; } \
  | LC_ALL=C sort 2>/dev/null > "$W/restored.sums" || fail work-full
find . -mindepth 1 -type d -print0 2>/dev/null \
  | LC_ALL=C sort -z 2>/dev/null > "$W/restored.dirs" || fail work-full
find . -type l -printf '%p//%l\0' 2>/dev/null \
  | LC_ALL=C sort -z 2>/dev/null > "$W/restored.links" || fail work-full
rh=$(wc -l < "$W/restored.sums")
echo "workspace-restore-check side=restored files=$rf notes=$rn bytes=$rb unreadable=$ru hashed=$rh dirs=$(z "$W/restored.dirs") links=$(z "$W/restored.links")"

# The live share: only the entries whose ctime is at or before the time of
# the snapshot. The agent and its sandbox write to the share all day, so a
# file changed after the snapshot, a new file and a deleted file are
# counted, not compared. The ctime, not the mtime: a copy keeps the mtime
# of its source, and only the ctime tells a change on the share. A folder
# that uid 10001 cannot read or search hides its files from each list, so
# those folders count with no ctime cut (closed-dirs): the chmod that
# closes one moves its ctime past the snapshot.
cd "$L"
# The share is a soft NFS mount: a drop of some seconds gives errors, and a
# list is then short. Each find of the share that fails leaves the file lost,
# also inside a pipe, which hides its exit code. An entry that is gone, deleted
# during the run, is no failure. In a variable for the shells of xargs too.
SHARE='
gone() {
  case "$(stat -c x "$1" 2>&1 > /dev/null)" in
    *": No such file or directory" | *": Not a directory") ;;
    *) return 1 ;;
  esac
}
find() {
  from=$1; shift
  command find "$from" -ignore_readdir_race "$@" || gone "$from" || : > "$W/lost"
}'
export W SHARE
eval "$SHARE"
# Cache folders, as kopia skips them (ignoreCacheDirectories, on by
# default: fs/ignorefs/ignorefs.go and internal/cachedir/cachedir.go of
# kopia v0.23.1, the version kopiur 0.10.20 pins; Child takes it with Lstat,
# so a link is no tag): a folder that holds a regular file CACHEDIR.TAG of at least 43
# bytes whose first 43 bytes are the signature of the cachedir spec. kopia
# keeps the folder and leaves it empty, so the check compares the folder and
# nothing in it (cache-dirs). Not the root: kopia would then keep nothing,
# and the check must fail. Only a tag whose ctime is at or before the
# snapshot: a tag written later did not make kopia skip anything, and
# must not hide a fault of the restore. By inode number, which holds no
# name: F is find on the share, pruned at each cache folder.
find . -mindepth 2 -type f -name CACHEDIR.TAG -size +42c ! -newerct "@$at" -print0 2>/dev/null \
  | xargs -0 -r sh -c '
    eval "$SHARE"; s=$1; shift
    for t; do
      { h=$(head -c 43 "$t") && { [ "$h" != "$s" ] || stat -c %i "${t%/*}"; }; } \
        || gone "$t" || : > "$W/lost"
    done
    true' sh 'Signature: 8a477f597d28d172789f06886806bc55' > "$W/cache.inums" || fail work-full
X=""
for i in $(LC_ALL=C sort -u "$W/cache.inums"); do X="$X -o -inum $i"; done
ld=$(LC_ALL=C sort -u "$W/cache.inums" | wc -l)
F() { find . \( -type d \( -false $X \) -prune -false \) -o "$@"; }
N() { F "$@" -printf x 2>/dev/null | wc -c; }
lf=$(N -type f)
lo=$(N -type f ! -newerct "@$at")
newer=$(N -type f -newerct "@$at")
lu=$(N -type f ! -newerct "@$at" ! -readable)
lc=$(N -type d \( ! -readable -o ! -executable \))
{ F -type f ! -newerct "@$at" -print0 2>/dev/null | xargs -0 -r sha256sum -- 2>/dev/null; } \
  | LC_ALL=C sort 2>/dev/null > "$W/live.sums" || fail work-full
F -type d ! -path . ! -newerct "@$at" -print0 2>/dev/null \
  | LC_ALL=C sort -z 2>/dev/null > "$W/live.dirs" || fail work-full
F -type l ! -newerct "@$at" -printf '%p//%l\0' 2>/dev/null \
  | LC_ALL=C sort -z 2>/dev/null > "$W/live.links" || fail work-full
# The hash, by path. A file only leaves the old set (a change moves its
# ctime), so each file still old after the hash was there and old during
# it, and must have its line in live.sums: the recount lists them after
# the hash, and each one with no line is a file sha256sum could not read
# (unhashed). sha256sum escapes a name with a backslash, a newline or (in
# newer coreutils) a carriage return: those few are compared by count.
lh=$(wc -l < "$W/live.sums")
nl='
'
cr=$(printf '\r')
{ grep -v '^\\' "$W/live.sums"; true; } | cut -c67- \
  | LC_ALL=C sort 2>/dev/null > "$W/live.hashed" || fail work-full
F -type f ! -newerct "@$at" ! -path '*\\*' ! -path "*$nl*" ! -path "*$cr*" -printf '%p\n' 2>/dev/null \
  | LC_ALL=C sort 2>/dev/null > "$W/live.after" || fail work-full
uh=$(LC_ALL=C comm -23 "$W/live.after" "$W/live.hashed" | wc -l)
odd=$(N -type f ! -newerct "@$at" \( -path '*\\*' -o -path "*$nl*" -o -path "*$cr*" \))
oddh=$(grep -c -e '^\\' -e "$cr" "$W/live.sums" || true)
[ "$oddh" -ge "$odd" ] || uh=$((uh + odd - oddh))
echo "workspace-restore-check side=live files=$lf older=$lo newer=$newer unreadable=$lu closed-dirs=$lc hashed=$lh dirs=$(z "$W/live.dirs") links=$(z "$W/live.links") cache-dirs=$ld unhashed=$uh"

# Each old file of the share that is not in the restore with the same path
# and SHA-256. A file the share changed between the list and now is not a
# fault of the restore: it is counted as changed. A name that sha256sum
# escapes (a line that starts with a backslash) is counted as missing.
# Then each old folder, and each old link with its target, not in the
# restore.
LC_ALL=C comm -23 "$W/live.sums" "$W/restored.sums" > "$W/miss" || fail work-full
only_restored=$(LC_ALL=C comm -13 "$W/live.sums" "$W/restored.sums" | wc -l)
LC_ALL=C comm -z -23 "$W/live.dirs" "$W/restored.dirs" > "$W/miss.dirs" || fail work-full
LC_ALL=C comm -z -23 "$W/live.links" "$W/restored.links" > "$W/miss.links" || fail work-full
missing=0
changed=0
while IFS= read -r line; do
  case "$line" in
    \\*) missing=$((missing + 1)); continue ;;
  esac
  p=${line#*  }
  if [ -n "$(find "$L/$p" -prune -type f ! -newerct "@$at")" ]; then
    missing=$((missing + 1))
    printf '%s\0' "$p" >> "$W/moved.in" || fail work-full
  else
    changed=$((changed + 1))
  fi
done < "$W/miss"
md=$(z "$W/miss.dirs")
ml=$(z "$W/miss.links")
cat "$W/miss.dirs" "$W/miss.links" >> "$W/moved.in" || fail work-full
# share-changed: the missing entries under a folder of the share (not its
# root, which changes with each new top entry) whose ctime is after the
# snapshot. A folder renamed after it moves its old files to new paths,
# and they show as missing; a missing entry under folders that did not
# change is a fault of the restore, and a second run does not help.
moved=$(xargs -0 -r sh -c '
  eval "$SHARE"; at=$1; shift
  for e; do
    d=${e%%//*}; d=${d%/*}
    while [ "$d" != . ] && [ -n "$d" ]; do
      if [ -n "$(find "$d" -prune -newerct "@$at" 2>/dev/null)" ]; then echo; break; fi
      d=${d%/*}
    done
  done' sh "$at" < "$W/moved.in" | wc -l)
echo "workspace-restore-check compare missing=$missing changed=$changed only-restored=$only_restored missing-dirs=$md missing-links=$ml moved=$moved"

bad=""
[ "$rf" -gt 0 ] || bad="$bad empty"
[ "$rn" -gt 0 ] || bad="$bad no-notes"
# A pass compares at least one file: a file that changed during the run is
# not compared.
[ "$lo" -gt 0 ] && [ $((lh - changed)) -gt 0 ] || bad="$bad nothing-to-compare"
[ "$ru" -eq 0 ] || bad="$bad unreadable"
[ "$lu" -eq 0 ] && [ "$lc" -eq 0 ] || bad="$bad live-unreadable"
[ "$rh" -eq "$rf" ] && [ "$uh" -eq 0 ] || bad="$bad hash"
other=$bad
[ "$missing" -eq 0 ] || bad="$bad content"
[ "$md" -eq 0 ] || bad="$bad dirs"
[ "$ml" -eq 0 ] || bad="$bad links"
# A share that dropped out, even for a moment, proves nothing: a find of it
# failed (lost), the last one here included, or a file still older than the
# snapshot has no hash (unhashed). Only a path closed for uid 10001 explains
# both (live-unreadable), and it must still be closed now.
find . > /dev/null
if [ $((lu + lc)) -gt 0 ]; then
  still=$(N \( -type d \( ! -readable -o ! -executable \) -o -type f ! -newerct "@$at" ! -readable \))
  [ "$still" -gt 0 ] || fail share-lost
elif [ -e "$W/lost" ] || [ "$uh" -gt 0 ]; then
  fail share-lost
fi
if [ -n "$bad" ]; then
  code=10
  if [ "$moved" -gt 0 ]; then
    bad="$bad share-changed"
    [ -n "$other" ] || [ "$moved" -ne $((missing + md + ml)) ] || code=12
  fi
  echo "workspace-restore-check result=failed reason=$(echo $bad | tr ' ' ',') agent=$AGENT files=$rf notes=$rn bytes=$rb"
  exit "$code"
fi
# A pass says something: at least half of the restored files, and one note,
# are the same on the share. Not .openclaw: OpenClaw writes its copy of the
# skills there again and again. Each step writes a file of its own, with no
# pipe, so a full memory volume is never a pass and never few-compared. grep
# ends with 1 when it selects no line, and with 2 on an error.
own() { grep -v '^[^ ]*  \./\.openclaw/' "$1" || [ $? -eq 1 ]; }
comm -12 "$W/live.sums" "$W/restored.sums" > "$W/both" || fail work-full
own "$W/both" > "$W/same" || fail work-full
own "$W/restored.sums" > "$W/all" || fail work-full
same=$(wc -l < "$W/same")
if [ "$same" -eq 0 ] || [ $((2 * same)) -lt "$(wc -l < "$W/all")" ] || ! grep -q '\.md$' "$W/same"; then
  echo "workspace-restore-check result=failed reason=few-compared agent=$AGENT files=$rf notes=$rn bytes=$rb"
  exit 13
fi
echo "workspace-restore-check result=ok agent=$AGENT files=$rf notes=$rn bytes=$rb"
