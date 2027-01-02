#!/bin/sh
# rasterio needs this library from the system, and the image of the app does not have it.
# This runs in an image of the same Debian release. It always ends with 0: without the library only
# the trees fail, and not the ground.
from="${FROM:-/usr/lib/x86_64-linux-gnu}"
to="${TO:-/work/system}"
name=libexpat.so.1
if mkdir -p "$to" && cp -L "$from/$name" "$to/$name"; then
  echo "SYSTEM $name: copied"
else
  echo "SYSTEM $name: not copied"
fi
exit 0
