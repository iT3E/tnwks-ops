#!/bin/sh
# database-port: the init step port of phase 4 of infra (tnwks-coe effort
# 0017, task 5.6; Design Doc 4.1.5 and section 9, owner ruling R17).
#
# It moves the stores of the families FAMILIES (state agent) from SQLite to
# PostgreSQL, once. The marker PORTED (.tnwks-database-ported) on agent-state
# makes it skip. The progress mark PROGRESS (.tnwks-database-port) lists one
# family on each line once its port published. The way back (port-back,
# database-back.sh) reads it, so it stays after the port.
#
# It copies CONFIG_SRC (openclaw-port.json: the connection and no override)
# to OPENCLAW_CONFIG_PATH, a writable copy in /tmp, with IDENTITY next to it,
# and applies again the override of each family in PROGRESS (a run that
# stopped). It runs "openclaw doctor --fix" on the copy (the preflight of the
# port refuses pending legacy migrations). For each family not in PROGRESS:
# the dry run, then the port, which publishes the override of the family into
# the copy, then PROGRESS. Then the "database" key of the copy must equal the
# one of GATEWAY (openclaw.json), with the keys sorted: a difference logs both
# sides (a URL user and password masked) and stops the start. Last, a dry run
# of the port back to sqlite of each family, logged,
# and then PORTED. A failure before the first port changes no store. Each
# failure stops the start of the pod and writes no marker.
set -eu

PROGRESS=${PROGRESS:?not set}
PORTED=${PORTED:?not set}
CONFIG_SRC=${CONFIG_SRC:?not set}
GATEWAY=${GATEWAY:?not set}
IDENTITY=${IDENTITY:?not set}
OPENCLAW_CONFIG_PATH=${OPENCLAW_CONFIG_PATH:?not set}
FAMILIES=${FAMILIES:-state agent}
NPM_CACHE=${NPM_CACHE:-/opt/openclaw/npm-cache}
OC=${OPENCLAW_CLI:-node /app/openclaw.mjs}
export OPENCLAW_CONFIG_PATH

say() { echo "port: $*"; }
fail() {
  echo "port: result=failed reason=$1" >&2
  exit 1
}
# put_list FILE FAMILY...: write FILE whole, one family on each line, synced.
# (A name of its own: sh has no local, and the loops of this script use f.)
put_list() {
  _pl_f=$1
  shift
  if [ "$#" -gt 0 ]; then printf '%s\n' "$@"; fi > "$_pl_f.partial" || fail mark
  sync "$_pl_f.partial" 2> /dev/null || sync
  mv "$_pl_f.partial" "$_pl_f" || fail mark
}

if [ -e "$PORTED" ]; then
  say "result=skipped reason=marker"
  exit 0
fi
done_list=
if [ -e "$PROGRESS" ]; then
  [ -r "$PROGRESS" ] || fail unreadable
  while IFS= read -r line || [ -n "$line" ]; do
    [ -n "$line" ] || continue
    case " $FAMILIES " in
      *" $line "*) done_list="$done_list $line" ;;
      *) fail bad-progress ;;
    esac
  done < "$PROGRESS"
fi

work=$(dirname "$OPENCLAW_CONFIG_PATH")
rm -rf "$work"
mkdir -p "$work" && chmod 0700 "$work" || fail config
cp "$CONFIG_SRC" "$OPENCLAW_CONFIG_PATH" && cp "$IDENTITY" "$work/" || fail config
# The port key has the connection and no override; the families of a run
# that stopped get their override again.
# shellcheck disable=SC2086
node -e '
  // port:prepare
  const fs = require("fs");
  const [p, ...done] = process.argv.slice(1);
  const c = JSON.parse(fs.readFileSync(p, "utf8"));
  const d = c.database;
  if (!d || !d.postgres || !d.postgres.connection) process.exit(3);
  if ((d.engine && d.engine !== "sqlite") || (d.families && Object.keys(d.families).length)) process.exit(3);
  if (done.length) {
    d.families = {};
    for (const f of done) d.families[f] = { engine: "postgres" };
  }
  fs.writeFileSync(p, JSON.stringify(c, null, 2));
' "$OPENCLAW_CONFIG_PATH" $done_list || fail config
if [ -d "$NPM_CACHE" ]; then
  cp -R "$NPM_CACHE" "$work/npm-cache" || fail config
  printf 'cache=%s\noffline=true\n' "$work/npm-cache" > "$work/npmrc" || fail config
  export NPM_CONFIG_USERCONFIG="$work/npmrc" npm_config_offline=true
fi

$OC doctor --fix --non-interactive || fail doctor
say "doctor=ok"
for f in $FAMILIES; do
  case " $done_list " in
    *" $f "*)
      say "family=$f result=skipped reason=progress"
      continue
      ;;
  esac
  $OC database port --family "$f" --to postgres --dry-run || fail "dry-run-$f"
  say "family=$f dry-run=ok"
  $OC database port --family "$f" --to postgres || fail "port-$f"
  done_list="$done_list $f"
  # shellcheck disable=SC2086
  put_list "$PROGRESS" $done_list
  say "family=$f to=postgres result=ok"
done

node -e '
  // port:compare. On a difference both sides go to the log, with the user and
  // password of a URL and the value of any password parameter masked.
  const fs = require("fs");
  const canon = (v) => Array.isArray(v) ? v.map(canon)
    : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, canon(v[k])]))
    : v;
  const db = (p) => JSON.stringify(canon(JSON.parse(fs.readFileSync(p, "utf8")).database ?? null));
  const copy = db(process.argv[1]), gateway = db(process.argv[2]);
  if (copy === gateway) process.exit(0);
  const mask = (x) => x.replace(/([a-z][a-z0-9+.-]*:\/\/)[^\s\/@"]+@/gi, "$1***@")
    .replace(/(passwor[d]=)[^\s&;"]+/gi, "$1***");
  console.error("port: compare copy=" + mask(copy));
  console.error("port: compare gateway=" + mask(gateway));
  process.exit(3);
' "$OPENCLAW_CONFIG_PATH" "$GATEWAY" || fail config-differs
say "compare=ok"

back=ok
for f in $FAMILIES; do
  if $OC database port --family "$f" --to sqlite --dry-run; then
    say "family=$f back-dry-run=ok"
  else
    say "family=$f back-dry-run=failed"
    back=failed
  fi
done
date -u "+%Y-%m-%dT%H:%M:%SZ ported $FAMILIES back=$back" > "$PORTED.partial" || fail mark
sync "$PORTED.partial" 2> /dev/null || sync
mv "$PORTED.partial" "$PORTED" || fail mark
families=$(printf '%s' "$FAMILIES" | tr ' ' ',')
if [ "$back" = ok ]; then
  say "result=ok families=$families back=ok"
else
  say "result=warn families=$families back=failed"
fi
