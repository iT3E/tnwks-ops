#!/usr/bin/env bash
# Step 3 of job.yaml. Keeps the state before the clean-up, in one transaction.
set -euo pipefail
trap 'rc=$?; [ "$rc" = 0 ] || echo "rehearsal result=failed step=snapshot"' EXIT
q() { psql -X -A -t -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate "$@"; }

q -1 -f /scripts/snapshot.sql
echo "rehearsal step=snapshot tables=$(q -c "select count(*) from pg_tables where schemaname = 'before'") newest-journal=$(q -c "select max(created_at)::date from before.transaction_journals")"
