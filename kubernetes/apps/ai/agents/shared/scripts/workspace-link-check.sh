#!/bin/sh
# The link check of a share (effort 0017, Design Doc section 4.1.4). A
# CronJob of each share runs it at 02:50 in the time zone of the dreaming
# cron of the gateway, ten minutes before that cron (03:00). A link at
# MEMORY.md, DREAMS.md or memory/, or a link in memory/, lets the next
# dreaming run of the gateway read and rewrite the file that the link names,
# out of the share. The check only reports: it mounts the share read only,
# prints one line for each link (the first 20), and ends with exit 1, so
# AgentPlatformCronJobFailed fires for its CronJob. It does not remove the
# link. Exit 2: the share is not there, or the walk of memory/ did not end in
# time. The image is busybox: sh, find and timeout.
set -u
SHARE=${LINK_CHECK_SHARE:-/share}
NAME=${LINK_CHECK_NAME:-share}
LIMIT=${LINK_CHECK_TIMEOUT:-120}

if [ ! -d "$SHARE" ] || [ -L "$SHARE" ]; then
  echo "workspace-link-check share=$NAME status=failed reason=no-share"
  exit 2
fi

links=0
for path in MEMORY.md DREAMS.md memory; do
  if [ -L "$SHARE/$path" ]; then
    echo "workspace-link-check share=$NAME status=link path=$path"
    links=$((links + 1))
  fi
done

# find does not follow a link (-P), so a link in memory/ is listed, not
# entered. A walk that does not end in time is a failure, not a pass.
if [ -d "$SHARE/memory" ] && [ ! -L "$SHARE/memory" ]; then
  if ! found=$(timeout "$LIMIT" find "$SHARE/memory" -type l); then
    echo "workspace-link-check share=$NAME status=failed reason=walk"
    exit 2
  fi
  if [ -n "$found" ]; then
    printf '%s\n' "$found" | head -n 20 | while IFS= read -r link; do
      echo "workspace-link-check share=$NAME status=link path=${link#"$SHARE"/}"
    done
    links=$((links + $(printf '%s\n' "$found" | wc -l)))
  fi
fi

if [ "$links" -gt 0 ]; then
  echo "workspace-link-check share=$NAME status=links count=$links"
  exit 1
fi
echo "workspace-link-check share=$NAME status=ok"
