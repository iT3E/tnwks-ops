#!/bin/sh
# Rewrites the store table (rewrite.sql) and prints one result line:
#   store-rewrite result=ok tables=<count>
#   store-rewrite result=failed reason=<reason>
# lock-timeout: another session held the table for all of LOCK_TIMEOUT.
# dead-rows: an older transaction or a standby still needs a deleted row, so
# the new files hold it too. The Job tries again after both.
# The output of psql stays here: the line holds counts and names only.
set -u

fail() {
  echo "store-rewrite result=failed reason=$1"
  exit 1
}

# Both limits are of the server, for each statement of this session. A session
# that waits for this lock makes later ones wait too, so the wait is short.
PGOPTIONS="-c lock_timeout=$LOCK_TIMEOUT -c statement_timeout=$STATEMENT_TIMEOUT"
export PGOPTIONS

out=$(psql -X -q -v ON_ERROR_STOP=1 -f "$(dirname "$0")/rewrite.sql" 2>&1)
code=$?
case $out in
  *"due to lock timeout"*) fail lock-timeout ;;
  *"due to statement timeout"*) fail statement-timeout ;;
esac
# 2: no connection. 3: an error of the script.
[ "$code" -eq 0 ] || fail "psql-exit-$code"

# One such line for each table that VACUUM FULL rewrote. A table that the role
# does not own gives a warning and no line.
tables=$(printf '%s\n' "$out" | grep -c 'nonremovable row versions')
[ "$tables" -gt 0 ] || fail no-table
if printf '%s\n' "$out" | grep -Eq '[1-9][0-9]* dead row versions cannot be removed yet'; then
  fail dead-rows
fi
echo "store-rewrite result=ok tables=$tables"
