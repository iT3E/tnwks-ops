#!/usr/bin/env bash
# Step 4 of job.yaml. Runs the clean-up of Firefly two times on the copy. A
# failure is kept for compare.sh, so the log also shows what a partial run did.
set -uo pipefail
cd "$APP_DIR" || exit 1

# Message texts only: colours, quoted text, addresses, SQL and numbers go out.
clean() {
  sed -E -e 's/\x1b\[[0-9;]*m//g' -e 's/SQLSTATE\[([0-9A-Z]+)\].*/SQLSTATE/' \
    -e '/(DETAIL|CONTEXT|SQL):/d' -e 's/"[^"]*"/"-"/g' -e "s/'[^']*'/'-'/g" \
    -e 's/[^ ]+@[^ ]+/-/g' -e 's/[0-9][0-9.,:]*/N/g' -e 's/^ +//; s/ +$//' \
    | cut -c1-160 | grep -v '^$' | sort | uniq -c | sort -rn | head -60
}

for run in 1 2; do
  begin=$(date +%s)
  php artisan firefly-iii:correct-database --no-ansi --no-interaction > "$WORK/run$run" 2>&1
  rc=$?
  echo "$rc" > "$WORK/rc$run"
  echo "rehearsal step=firefly run=$run exit=$rc seconds=$(($(date +%s) - begin)) steps-started=$(grep -c 'Now executing' "$WORK/run$run") steps-done=$(grep -cE 'Command .* took' "$WORK/run$run")"
  grep -oE 'SQLSTATE\[[0-9A-Z]+\]' "$WORK/run$run" | sort | uniq -c
  grep -vE 'Now executing|Command .* took' "$WORK/run$run" | clean | sed "s/^/run$run /"
done
grep -oE 'Command .* took [0-9.]+' "$WORK/run1" | awk '{print $NF, $2}' | sort -rn | head -5 | sed 's/^/slowest /'

# The API tokens stay valid only when the key pair stays the same.
same=yes
for k in oauth-private.key oauth-public.key; do
  cmp -s "/keys-secret/$k" "$APP_DIR/storage/$k" || same=no
done
echo "rehearsal keys-same=$same modes=$(stat -c %a storage/oauth-private.key),$(stat -c %a storage/oauth-public.key)"
echo "$same" > "$WORK/keys-same"
exit 0
