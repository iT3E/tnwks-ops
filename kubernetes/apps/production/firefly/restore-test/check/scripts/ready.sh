#!/usr/bin/env bash
# Step 2 of job.yaml. One look at the scratch copy. It passes when the copy is
# out of recovery and the server start is the one of the look before: the
# backup plugin restarts the instance once after the bootstrap. Otherwise it
# exits 1 and the kubelet starts it again, later each time.
set -uo pipefail
q() { psql -X -A -t -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate "$@"; }

now=$(q -c "select pg_is_in_recovery()::text || ' ' || pg_postmaster_start_time()" 2>/dev/null || echo down)
last=$(cat "$WORK/server-start" 2>/dev/null || echo none)
echo "$now" > "$WORK/server-start"
case "$now" in
  "false "*) [ "$now" = "$last" ] || { echo "rehearsal step=ready first-look"; exit 1; } ;;
  *) echo "rehearsal step=ready copy-not-up"; exit 1 ;;
esac

# The network policy must keep this pod away from the live database.
if PGCONNECT_TIMEOUT=5 q -h "$LIVE_HOST" -c "select 1" >/dev/null 2>&1; then
  echo "rehearsal step=ready live-database-reachable"; exit 1
fi
echo "rehearsal step=ready live-database=not-reachable"
