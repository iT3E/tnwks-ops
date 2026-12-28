#!/bin/sh
# Stores two dummy entries and deletes one (job.yaml). The other stays, so the
# table is not empty after the purge.
set -eu
umask 077
mkdir -p "$OPENCLAW_STATE_DIR" "$TMPDIR" "$HOME"
store() { node /app/openclaw.mjs secrets store "$@"; }

printf %s "$KEPT" | store set PURGE_TEST_KEPT --kind secret --value-file -
printf %s "$MARKER" | store set PURGE_TEST --kind secret --value-file -
store rm PURGE_TEST --yes
store list --plain > "$TMPDIR/list"
grep -qw PURGE_TEST_KEPT "$TMPDIR/list"
if grep -qw PURGE_TEST "$TMPDIR/list"; then
  echo "store: result=fail the list still shows the deleted entry"
  exit 1
fi
echo "store: result=ok the list hides the deleted entry"
