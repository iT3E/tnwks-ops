#!/bin/sh
# The scan of the finance workspace before the move (task 7.1 of effort 0007,
# Design Doc section 4.2.4). After the move no sandbox reaches the read port of
# the finance app, so a script of the workspace that calls it must change to
# read a file. This scan finds the files that name the proxy of the finance
# app, its read port or its API path.
#
# It prints the path of each such file under the workspace, its kind and
# which words it names, and counts. Never a line of a file or a value (R6).
# The names stay in the cluster: no pull request, commit or issue holds them.
#
# The argument is the workspace directory. It reads only, and exits 0 when the
# scan ran, with or without a hit. Exit 1 only when the workspace is not there.
set -u
W=${1:-/home/node/data/state/workspace}
if [ ! -d "$W" ]; then
  echo "move-scan result=failed reason=no-workspace"
  exit 1
fi
scanned=$(find "$W" -type f 2>/dev/null | wc -l)
if ! hits=$(mktemp 2> /dev/null); then
  echo "move-scan result=failed reason=no-tmp"
  exit 1
fi
# The words: the host of the proxy, the read port as a number on its own, and
# the API path of the finance app.
grep -rlF -- 'firefly-proxy' "$W" 2>/dev/null | sed 's/$/\tfirefly-proxy/' >> "$hits"
grep -rlE -- '(^|[^0-9])8081([^0-9]|$)' "$W" 2>/dev/null | sed 's/$/\t8081/' >> "$hits"
grep -rlF -- '/api/v1' "$W" 2>/dev/null | sed 's/$/\t\/api\/v1/' >> "$hits"
files=0
scripts=0
cut -f 1 "$hits" | LC_ALL=C sort -u > "$hits.names"
while IFS= read -r f; do
  words=$(awk -F '\t' -v f="$f" '$1 == f { print $2 }' "$hits" | LC_ALL=C sort -u | paste -sd, -)
  case "$f" in
    *.py|*.sh|*.js|*.mjs|*.cjs|*.ts|*.rb|*.pl) kind=script ;;
    *.md|*.txt) kind=note ;;
    *) if [ -x "$f" ]; then kind=script; else kind=other; fi ;;
  esac
  if [ "$kind" = script ]; then scripts=$((scripts + 1)); fi
  files=$((files + 1))
  echo "move-scan file=${f#"$W"/} kind=$kind words=$words"
done < "$hits.names"
rm -f "$hits" "$hits.names"
echo "move-scan result=ok scanned=$scanned files=$files scripts=$scripts"
