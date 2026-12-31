#!/usr/bin/env bash
# Step 5 of job.yaml. Compares each table with its state before the clean-up.
set -euo pipefail
trap 'rc=$?; [ "$rc" = 0 ] || echo "rehearsal result=failed step=compare"' EXIT
q() { psql -X -A -t -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate "$@"; }

q -f /scripts/compare.sql

# Nothing compared is not a pass.
tables=$(q -c "select count(*) from pg_tables where schemaname = 'before'")
rows=$(q -c "select count(*) from before.transactions")
rc1=$(cat "$WORK/rc1") rc2=$(cat "$WORK/rc2") keys=$(cat "$WORK/keys-same")
echo "rehearsal tables=$tables transactions=$rows run1=$rc1 run2=$rc2 keys-same=$keys"
[ "$tables" -ge 59 ] && [ "$rows" -gt 0 ] || { echo "rehearsal reason=partial-copy"; exit 1; }
[ "$rc1" = 0 ] && [ "$rc2" = 0 ] || { echo "rehearsal reason=clean-up-failed"; exit 1; }
[ "$keys" = yes ] || { echo "rehearsal reason=keys-changed"; exit 1; }
echo "rehearsal result=ok"
