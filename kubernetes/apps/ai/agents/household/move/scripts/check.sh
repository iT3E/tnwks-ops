#!/bin/sh
# The check of the scratch claim of the hand-over (the dry run of the move,
# and step 6): it reads the restored copy of the finance state, read only, and
# prints only counts, sizes and the names of the top-level directories. Never
# the name of a file below the top level or a content.
#
#   check.sh <dir> <agent id of the database: main for the dry run, finance
#             for the move>
#
# The last line: move-check result=ok, or move-check result=failed
# reason=<list>.
set -u
D=${1:-/move}
AGENT=${2:-finance}
bad=""
find "$D" -mindepth 1 -maxdepth 1 -type d -printf 'move-check top type=d mode=%m name=%f\n' | LC_ALL=C sort
files=$(find "$D" -type f 2>/dev/null | wc -l)
bytes=$(find "$D" -type f -printf '%s\n' 2>/dev/null | awk '{ s += $1 } END { printf "%d\n", s }')
unreadable=$(find "$D" -mindepth 1 ! -readable ! -type l 2>/dev/null | wc -l)
echo "move-check files=$files bytes=$bytes unreadable=$unreadable"
[ "$files" -gt 0 ] || bad="$bad empty"
[ "$unreadable" -eq 0 ] || bad="$bad unreadable"
if [ -d "$D/state/workspace" ]; then
  echo "move-check workspace-files=$(find "$D/state/workspace" -type f | wc -l)"
else
  bad="$bad no-workspace"
fi
db="$D/state/agents/$AGENT/agent/openclaw-agent.sqlite"
if [ -f "$db" ]; then echo "move-check agent-database=$AGENT bytes=$(stat -c %s "$db")"; else bad="$bad no-agent-database"; fi
if [ "$AGENT" = finance ]; then
  snaps=$(find "$D/move-snapshot" -mindepth 2 -maxdepth 2 -name manifest.json 2>/dev/null | wc -l)
  echo "move-check move-snapshots=$snaps"
  [ "$snaps" -eq 1 ] || bad="$bad move-snapshots"
fi
if [ -d "$D/vault" ]; then
  echo "move-check vault-notes=$(find "$D/vault" -type f -name '*.md' | wc -l)"
else
  echo "move-check vault-notes=none"
fi
if [ -n "$bad" ]; then
  echo "move-check result=failed reason=$(echo $bad | tr ' ' ',')"
  exit 1
fi
echo "move-check result=ok"
