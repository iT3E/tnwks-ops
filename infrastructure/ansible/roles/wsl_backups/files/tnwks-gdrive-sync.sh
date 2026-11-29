#!/bin/bash
# tnwks-gdrive-sync — copy what's new on nfs-server's /gdrive-sync export into
# the host folder C:\ProgramData\tnwks-backups\nfs-gdrive-sync (role
# windows_backups), which Google Drive for desktop backs up, and keep the
# newest $KEEP files per subfolder there (docs/operations/backups.md).
#
# Least privilege: this unit is the only thing that touches that folder, and
# it mounts only that one folder, plus the export read-only, both inside the
# unit's own mount namespace (PrivateMounts), so neither mount outlives the
# run or is visible to anything else. Writers (cluster jobs, e.g. UniFi's
# unifi-gdrive-copy) only ever see the export. On the host, the account of
# the distro may make files only in the subfolders that the role made
# (backups_gdrive_subdirs): a file of the export in another place is not
# copied, and the run fails.
set -euo pipefail

DRIVE_FOLDER='C:\ProgramData\tnwks-backups\nfs-gdrive-sync'
EXPORT="${EXPORT:-10.5.0.3:/gdrive-sync}"
KEEP="${KEEP:-30}"
D=/run/tnwks-gdrive-sync

mkdir -p "$D/drive" "$D/nfs"
cleanup() { umount "$D/nfs" 2>/dev/null || true; umount "$D/drive" 2>/dev/null || true; }
trap cleanup EXIT

mount -t drvfs "$DRIVE_FOLDER" "$D/drive" -o umask=077
mount -t nfs4 -o ro,soft,timeo=150,retrans=2 "$EXPORT" "$D/nfs"

# New files only: a copy that's already in the folder is never rewritten.
copied=0
skipped=0
while IFS= read -r -d '' f; do
  rel=${f#"$D/nfs/"}
  [[ -e "$D/drive/$rel" ]] && continue
  # Only a file directly in a subfolder that the host folder has.
  if [[ $rel != */* || ${rel#*/} == */* || ! -d "$D/drive/${rel%%/*}" ]]; then
    echo "not copied: $rel (no host folder for it: backups_gdrive_subdirs, role windows_backups)" >&2
    skipped=$((skipped + 1))
    continue
  fi
  cp --preserve=timestamps "$f" "$D/drive/$rel.part"
  mv "$D/drive/$rel.part" "$D/drive/$rel"
  echo "copied $rel"
  copied=$((copied + 1))
done < <(find "$D/nfs" -type f ! -name '*.part' ! -name .last-success -print0)
echo "$copied new file(s)"

# Rotation per subfolder (unifi/, ...): keep the newest $KEEP.
find "$D/drive" -mindepth 1 -maxdepth 1 -type d -print0 | while IFS= read -r -d '' dir; do
  find "$dir" -maxdepth 1 -type f ! -name .last-success -printf '%T@ %p\n' | sort -rn | tail -n +"$((KEEP + 1))" | cut -d' ' -f2- |
    while IFS= read -r old; do rm -- "$old"; echo "pruned ${old#"$D/drive/"}"; done
done

if ((skipped > 0)); then
  echo "$skipped file(s) not copied" >&2
  exit 1
fi

# The time of this run, the last one that succeeded, in each subfolder: the
# status task of the host (role windows_backups) reads when each file was
# written, and an alert fires when that is over 36 hours ago.
find "$D/drive" -mindepth 1 -maxdepth 1 -type d -print0 | while IFS= read -r -d '' dir; do
  date +%s >"$dir/.last-success"
done
