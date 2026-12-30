#!/bin/bash
# Builds the data of the router from open map files, and switches to it only
# when a test route passes (docs/apps/ski-planner.md, "The router").
#
#   /data/sets/<time>/   tiles.tar, valhalla.json, SHA256SUMS, inputs
#   /data/current        a link to the set in use; the set before it stays
set -euo pipefail

data=/data
work=/work
export TMPDIR="$work/tmp"
mkdir -p "$TMPDIR" "$data/sets"

exec 9> "$data/.lock"
flock -n 9 || { echo "another build runs"; exit 0; }

now=$(date +%s)
inputs="$(valhalla_build_tiles --version 2>&1 | tr '\n' ' ')$MAP_FILES"
if [[ -s $data/current/inputs && $(cat "$data/current/inputs") == "$inputs" ]]; then
  age=$(( (now - $(stat -c %Y "$data/current/inputs")) / 86400 ))
  if (( age < MAX_AGE_DAYS )); then
    echo "nothing to do: the data is $age days old"
    exit 0
  fi
fi

# A build that fails downloads everything again, so wait 6 hours between two.
if [[ -e $data/.attempt ]] && (( now - $(stat -c %Y "$data/.attempt") < 21600 )); then
  echo "the last attempt is less than 6 hours old: wait"
  exit 0
fi
touch "$data/.attempt"

cd "$work"
files=()
for path in $MAP_FILES; do
  name="$(basename "$path")-latest.osm.pbf"
  url="https://download.geofabrik.de/$path-latest.osm.pbf"
  curl -fsSL --retry 3 -o "$name" "$url"
  curl -fsSL --retry 3 -o "$name.md5" "$url.md5"
  md5sum -c "$name.md5"
  files+=("$work/$name")
done
du -ch "${files[@]}" | tail -n 1

valhalla_build_config \
  --mjolnir-tile-dir "$work/tiles" \
  --mjolnir-tile-extract "$work/tiles.tar" \
  --mjolnir-admin "$work/admin.sqlite" \
  --mjolnir-timezone "$work/timezones.sqlite" \
  --mjolnir-concurrency "$THREADS" > build.json

mkdir -p tiles
valhalla_build_admins -c build.json "${files[@]}"
# The date of a trip needs the time zones.
valhalla_build_timezones > timezones.sqlite
test -s timezones.sqlite
valhalla_build_tiles -c build.json "${files[@]}"
valhalla_build_extract -c build.json -v --overwrite

# The new set, in its place but not in use yet.
name="$(date -u +%Y%m%dT%H%M%SZ)"
set="$data/sets/$name"
trap 'rm -rf "$set"' ERR
mkdir "$set"
cp tiles.tar "$set/tiles.tar"
valhalla_build_config \
  --mjolnir-tile-dir "" \
  --mjolnir-tile-extract "$set/tiles.tar" > "$set/valhalla.json"
(cd "$set" && sha256sum tiles.tar valhalla.json > SHA256SUMS)

# One route between the two state capitals, with a date: the two files join,
# and the date works. Between 2 and 4 hours is right.
day=$(date -d tomorrow +%F)
request='{"locations":[{"lat":47.0379,"lon":-122.9007},{"lat":44.9429,"lon":-123.0351}],"costing":"auto","date_time":{"type":1,"value":"'"$day"'T10:00"}}'
valhalla_service "$set/valhalla.json" route "$request" > route.json
python3 -c '
import json
seconds = json.load(open("route.json"))["trip"]["summary"]["time"]
print(f"test route: {seconds / 60:.0f} minutes")
assert 7200 <= seconds <= 14400, seconds
'

printf '%s' "$inputs" > "$set/inputs"
ln -sfn "sets/$name" "$data/current.new"
mv -T "$data/current.new" "$data/current"
trap - ERR
rm -f "$data/.attempt"
echo "in use: $name, $(du -sh "$set" | cut -f1)"

# Keep two sets: the one in use and the one before it.
find "$data/sets" -mindepth 1 -maxdepth 1 -type d | sort | head -n -2 | xargs -r rm -rf
