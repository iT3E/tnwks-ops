#!/bin/sh
# Step 4 of the move of the finance agent (Design Doc of effort 0007, section
# 4.3.2): a copy of the finance state to the scratch volume of the move. The
# finance pod is at zero replicas (step 3), so no process writes the state.
#
# It copies `state/` and the old seed of the vault `vault/` (when it is
# there), never `archives/`: the archives are not part of the move. It
# refuses a scratch volume that holds a state already. Then it compares the
# count of files and the bytes of each side.
#
# One line, with no name below the top level: `move-copy result=ok files=<n>
# bytes=<n> vault-notes=<n|none>` or `move-copy result=failed reason=<kind>`.
set -eu
umask 077
SRC=${1:-/src}
DST=${2:-/dst}
reason=start
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "move-copy result=failed reason=$reason"; fi' EXIT
reason=no-state
test -d "$SRC/state/workspace"
reason=not-empty
test ! -e "$DST/state"
reason=copy
cp -a "$SRC/state" "$DST/state"
notes=none
if [ -d "$SRC/vault" ]; then
  cp -a "$SRC/vault" "$DST/vault"
  notes=$(find "$DST/vault" -type f -name '*.md' | wc -l)
fi
count() { find "$1" -type f | wc -l; }
size() { find "$1" -type f -printf '%s\n' | awk '{ s += $1 } END { printf "%d\n", s }'; }
reason=compare
files=$(count "$SRC/state")
bytes=$(size "$SRC/state")
test "$files" -eq "$(count "$DST/state")"
test "$bytes" -eq "$(size "$DST/state")"
if [ -d "$SRC/vault" ]; then
  test "$(count "$SRC/vault")" -eq "$(count "$DST/vault")"
fi
echo "move-copy result=ok files=$files bytes=$bytes vault-notes=$notes"
