#!/bin/sh
# Turn the tile from degrees into UTM metres, and read the heights at the survey
# marks. It prints no miss: measure.py picks the marks first.
set -eu

tile=/work/tile.tif
utm=/work/utm.tif
cd /work

gdalinfo --version
# -s_srs: the tile says only "NAD 83". That this is the version of 2011 is our
# assumption (docs/apps/ski-elevation.md).
gdalwarp -q -s_srs "$SOURCE_CRS" -t_srs "$TARGET_CRS" -tr 10 10 -tap \
  -r bilinear -ot Float32 -dstnodata -9999 -wm 64 --config GDAL_CACHEMAX 64 \
  -co TILED=YES -co COMPRESS=DEFLATE -co PREDICTOR=3 -co BIGTIFF=IF_SAFER \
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
# The most memory of this step, where the kernel tells it.
cat /sys/fs/cgroup/memory.peak 2>/dev/null || true
