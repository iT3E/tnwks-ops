#!/bin/sh
# Stores two dummy entries and deletes one (job.yaml). The other stays, so the
# table is not empty after the purge.
set -eu
umask 077
mkdir -p "$OPENCLAW_STATE_DIR" "$TMPDIR" "$HOME"
store() { node /app/openclaw.mjs secrets store "$@"; }

# Flux applies the cluster and the Job together, and the Job has no retry: wait
# here for the first connection to the database, for 15 minutes at most.
node -e '
  const { hostname, port } = new URL(process.env.OPENCLAW_DATABASE_DSN);
  const end = Date.now() + 15 * 60_000;
  const next = () => {
    if (Date.now() > end) {
      console.log("store: result=fail no connection to the database");
      process.exit(1);
    }
    setTimeout(attempt, 5000);
  };
  const attempt = () => {
    const socket = require("net").connect({ host: hostname, port: Number(port || 5432) });
    socket.setTimeout(5000, () => socket.destroy(new Error("timeout")));
    socket.once("connect", () => process.exit(0));
    socket.once("error", next);
  };
  attempt();
'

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
