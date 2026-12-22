#!/bin/sh
# database-back: the init step port-back of the way back of a gateway from
# its database cluster (tnwks-coe effort 0017: phase 4 of infra, phase 6 of
# household; Design Doc section 9 and owner ruling R17).
#
# The init step port (the port phase) writes, on agent-state, the progress mark
# PROGRESS (.tnwks-database-port), one family on each line once its port to
# PostgreSQL published, and the marker PORTED (.tnwks-database-ported) at the
# end. port-back runs when one of the two is there. With neither it skips
# (reason=not-ported) and runs nothing. With PORTED and no PROGRESS it fails
# (reason=no-progress): it does not guess the families.
#
# It copies CONFIG_SRC (openclaw-port-back.json: the config of the gateway
# with the connection and the overrides of the port) to OPENCLAW_CONFIG_PATH,
# a writable copy in /tmp, with IDENTITY next to it, and keeps on the copy the
# overrides of the listed families only. For each listed family it runs
# "openclaw database port --family F --to sqlite --dry-run", then the port,
# which removes the override of F from the copy (sqlite is the default).
# After each family it writes PROGRESS again without it, so a stop between two
# families ports back only the rest at the next start. At the end no override
# may be left on the copy; then it removes PORTED, then PROGRESS. A failure
# stops the start of the pod and removes no mark.
#
# With the argument config (the step recover-lock) it stops after the
# copy: it writes the copy with the overrides of the listed families, logs
# "config families=...", and ports nothing. With no mark it fails then
# (reason=not-ported), because there is no copy to read.
set -eu

PROGRESS=${PROGRESS:?not set}
PORTED=${PORTED:?not set}
CONFIG_SRC=${CONFIG_SRC:?not set}
IDENTITY=${IDENTITY:?not set}
OPENCLAW_CONFIG_PATH=${OPENCLAW_CONFIG_PATH:?not set}
OC=${OPENCLAW_CLI:-node /app/openclaw.mjs}
MODE=${1:-back}

say() { echo "port-back: $*"; }
fail() {
  echo "port-back: result=failed reason=$1" >&2
  exit 1
}
# put_list FILE FAMILY...: write FILE whole, one family on each line, synced.
# Its own variable name: a plain f is the f of the loop of the families.
put_list() {
  _pl_f=$1
  shift
  if [ "$#" -gt 0 ]; then printf '%s\n' "$@"; fi > "$_pl_f.partial" || fail mark
  sync "$_pl_f.partial" 2> /dev/null || sync
  mv "$_pl_f.partial" "$_pl_f" || fail mark
}

case "$MODE" in
  back | config) ;;
  *) fail "mode-$MODE" ;;
esac
if [ ! -e "$PROGRESS" ] && [ ! -e "$PORTED" ]; then
  [ "$MODE" = back ] || fail not-ported
  say "result=skipped reason=not-ported"
  exit 0
fi
# The DSN comes from an optional key of the Secret of the cluster, so the pod
# starts when that Secret is gone. With a mark, port-back needs it.
[ -n "${OPENCLAW_DATABASE_DSN:-}" ] || fail no-dsn
[ -e "$PROGRESS" ] || fail no-progress
[ -r "$PROGRESS" ] || fail unreadable
families=
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    state | agent | workboard | logbook | team-reports) families="$families $line" ;;
    "") ;;
    *) fail bad-progress ;;
  esac
done < "$PROGRESS"

work=$(dirname "$OPENCLAW_CONFIG_PATH")
rm -rf "$work"
mkdir -p "$work" && chmod 0700 "$work" || fail config
cp "$CONFIG_SRC" "$OPENCLAW_CONFIG_PATH" && cp "$IDENTITY" "$work/" || fail config
# The overrides of the listed families only, and each of them postgres.
# shellcheck disable=SC2086
node -e '
  const fs = require("fs");
  const [p, ...keep] = process.argv.slice(1);
  const c = JSON.parse(fs.readFileSync(p, "utf8"));
  const f = (c.database && c.database.families) || {};
  for (const k of Object.keys(f)) if (!keep.includes(k)) delete f[k];
  if (!keep.every((k) => f[k] && f[k].engine === "postgres")) process.exit(3);
  if (c.database && Object.keys(f).length === 0) delete c.database.families;
  fs.writeFileSync(p, JSON.stringify(c, null, 2));
' "$OPENCLAW_CONFIG_PATH" $families || fail config
if [ "$MODE" = config ]; then
  say "config families=$(printf '%s' "$families" | sed 's/^ //; s/ /,/g')"
  exit 0
fi

rest=$families
for f in $families; do
  $OC database port --family "$f" --to sqlite --dry-run || fail "dry-run-$f"
  say "family=$f dry-run=ok"
  $OC database port --family "$f" --to sqlite || fail "port-$f"
  left=
  for g in $rest; do
    [ "$g" = "$f" ] || left="$left $g"
  done
  rest=$left
  # shellcheck disable=SC2086
  put_list "$PROGRESS" $rest
  say "family=$f to=sqlite result=ok"
done
node -e '
  const c = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
  const f = (c.database && c.database.families) || {};
  process.exit(Object.keys(f).length === 0 ? 0 : 3);
' "$OPENCLAW_CONFIG_PATH" || fail override-left
rm -f "$PORTED"
sync
rm -f "$PROGRESS"
sync
say "result=ok families=$(printf '%s' "$families" | sed 's/^ //; s/ /,/g')"
