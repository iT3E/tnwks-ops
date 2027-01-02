#!/bin/sh
# Turn the tile from degrees into UTM metres, and read the heights at the survey
# marks. It prints no miss: spots.py picks the marks first.
set -eu

tile=/work/tile.tif
utm=/work/utm.tif
cd /work

gdalinfo --version
# What the tile says about its own system.
gdalinfo "$tile" | sed -n '/^Coordinate System/,/^Corner/p'

# The most memory of a program alone, without the file cache. Some versions of this tool print
# four times the number, so the check has the same number from the kernel (VmHWM) beside it.
# Without the tool the step goes on.
if time -f "timer check: %M KiB" awk '/^VmHWM/ { print }' /proc/self/status; then
  timed() { time -f "$1: most memory %M KiB, %e s" "$@"; }
else
  echo "timer check: not usable here"
  timed() { "$@"; }
fi
# -s_srs: the tile says only "NAD 83". That this is the version of 2011 is our
# assumption (docs/apps/ski-elevation.md).
# The line of docs/spot-ground.md in tnwks-ski-planner, with -q and the zone of this tile. The step
# sets GDAL_CACHEMAX, which changes the memory and not the result.
timed gdalwarp -q -s_srs "$SOURCE_CRS" -t_srs "$TARGET_CRS" -tr 10 10 -tap \
  -r bilinear -co COMPRESS=DEFLATE -co TILED=YES \
  "$tile" "$utm"

awk -F, '!/^#/ && $1 != "pid" { print $2, $3 }' /scripts/marks.csv > lon_lat
gdaltransform -s_srs "$SOURCE_CRS" -t_srs "$TARGET_CRS" -output_xy < lon_lat > east_north
# The 3 x 3 cells around each mark, for the rule of gentle ground.
awk '{ for (r = -1; r <= 1; r++) for (c = -1; c <= 1; c++) printf "%.3f %.3f\n", $1 + 10 * c, $2 + 10 * r }' \
  east_north > around
gdallocationinfo -valonly -geoloc "$utm" < around > cells
gdallocationinfo -valonly -r bilinear -geoloc "$utm" < east_north > converted
gdallocationinfo -valonly -r bilinear -geoloc "$tile" < lon_lat > original

ls -ln "$tile" "$utm"
# Nothing is removed from here, so this is also the most disk.
du -sk /work
# The peak of the kernel has the file cache in it, which goes when the room is needed. In
# memory.events, "max" counts how often the limit was hit.
cd /sys/fs/cgroup
grep -E '^(anon|file|inactive_file|active_file|slab) ' memory.stat || true
for name in memory.peak memory.max memory.events; do
  echo "$name:" $(cat "$name" || true)
done
