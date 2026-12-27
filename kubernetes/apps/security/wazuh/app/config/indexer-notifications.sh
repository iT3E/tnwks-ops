#!/bin/bash
# Step 1 of the start hook of the indexer (../../ks.yaml): reconcile the one
# Alertmanager channel. A failed hook makes the kubelet restart the container,
# so each request is sent again while the indexer gives no answer or a server
# error, until the deadline of the hook. Each wait, retry and failure writes one
# line to the log of the container (kubectl logs).
set -euo pipefail

# The first deadline is for the wait for a yellow cluster only: 10800
# seconds. After a hard stop the indexer replays the translog of its shards, and
# one large shard can take longer than 1800 seconds. A restart in that time loses the replay, so the
# next start begins again. The kubelet runs no probe before the hook ends, so
# the startup probe does not cut this wait.
deadline=$(( $(date +%s) + 10800 ))

# One line with the UTC time, to the log of the container and to stderr. No line
# holds a credential, a certificate or a response body. The hook runs as root,
# but the entrypoint drops PID 1 to the service user, and root can not open
# the stderr of another user's process without CAP_SYS_PTRACE. So if the write
# as root fails, the line is written as the service user. That stderr is a
# pipe that the runtime made as root, so the writer keeps only
# CAP_DAC_OVERRIDE to open it.
log() {
    local line
    line="$(date -u +%Y-%m-%dT%H:%M:%SZ) wazuh-indexer start hook, notifications: $*"
    { printf '%s\n' "$line" >> /proc/1/fd/2; } 2>/dev/null \
        || printf '%s\n' "$line" | setpriv --reuid=wazuh-indexer --regid=wazuh-indexer --init-groups \
            --inh-caps=-all,+dac_override --ambient-caps=+dac_override \
            /bin/sh -c 'cat >> /proc/1/fd/2' 2>/dev/null \
        || true
    printf '%s\n' "$line" >&2
}

enabled=$(cat /notifications/notifications-enabled)
case "$enabled" in
    true|false) ;;
    *) log "failed, the notification setting is not true or false"; exit 1 ;;
esac

certs=/usr/share/wazuh-indexer/config/certs
indexer=https://wazuh-indexer.security.svc.cluster.local:9200
health="$indexer/_cluster/health?wait_for_status=yellow&timeout=5s"
configs=$indexer/_plugins/_notifications/configs
channel=tnwks-wazuh-alertmanager
response=$(mktemp)
trap 'rm -f "$response"' EXIT

# The seconds that one try may take: at most $1, and not past the deadline.
budget() {
    local left=$(( deadline - $(date +%s) ))
    if (( left > $1 )); then left=$1; fi
    if (( left < 1 )); then left=1; fi
    echo "$left"
}

# Wait 5 seconds before the next try of $1, or fail if the deadline comes first.
pause() {
    if (( $(date +%s) + 5 > deadline )); then
        log "$1: failed ($2), no time is left before the deadline"
        exit 1
    fi
    log "$1: try again in 5 s ($2)"
    sleep 5
}

# Send one request over loopback with the admin certificate. $status is the
# HTTP status, or 000 if no answer came. The body is in $response.
send() {
    local code=0
    status=$(curl --silent --cacert "$certs/root-ca.pem" --cert "$certs/admin.pem" \
        --key "$certs/admin-key.pem" --connect-timeout 2 --max-time "$(budget 10)" \
        --resolve wazuh-indexer.security.svc.cluster.local:9200:127.0.0.1 \
        --output "$response" --write-out '%{http_code}' "$@" 2>/dev/null) || code=$?
    detail="HTTP $status"
    if [ "$code" != 0 ]; then
        status=000
        detail="HTTP 000, curl exit $code"
    fi
}

# Send a request until it gets an answer that is not a server error. $tries
# counts the tries.
request() {
    local what=$1
    shift
    tries=0
    while true; do
        tries=$(( tries + 1 ))
        send "$@"
        case "$status" in
            000|5??) pause "$what" "$detail" ;;
            *) return 0 ;;
        esac
    done
}

# Send a read until it gets HTTP 200.
wait_for() {
    local what=$1
    shift
    while true; do
        send "$@"
        if [ "$status" = 200 ]; then
            return 0
        fi
        pause "$what" "$detail"
    done
}

wait_for "cluster health" "$health"
log "cluster health: yellow or green (HTTP 200)"

# The deadline of the writes of both steps: 300 seconds from the yellow cluster.
# This step writes it for step 2 (dashboard/indexer-auth.sh).
deadline=$(( $(date +%s) + 300 ))
echo "$deadline" > /tmp/wazuh-indexer-hook-deadline

# Read the channel: $status is 200 or 404. This ID is managed here. Refuse to
# change a differently named or typed object.
check_channel() {
    request "channel check" "$configs/$channel"
    case "$status" in
        200|404) ;;
        *) log "channel check: failed ($detail)"; exit 1 ;;
    esac
    if [ "$status" = 200 ]; then
        if ! grep -Fq "\"name\":\"$channel\"" "$response" || ! grep -Fq '"config_type":"webhook"' "$response"; then
            log "channel check: failed, the Alertmanager channel ID is already in use"
            exit 1
        fi
    fi
}

check_channel

if [ "$enabled" = false ]; then
    if [ "$status" = 200 ]; then
        # A 404 means that an earlier try removed the channel.
        request "channel delete" --request DELETE "$configs/$channel"
        case "$status" in
            2??|404) log "channel delete: done ($detail)" ;;
            *) log "channel delete: failed ($detail)"; exit 1 ;;
        esac
    fi
    exit 0
fi

config='{"name":"tnwks-wazuh-alertmanager","description":"tnwks Wazuh findings","config_type":"webhook","is_enabled":true,"webhook":{"url":"http://alertmanager-wazuh.monitoring.svc.cluster.local:9093/api/v2/alerts","method":"POST","header_params":{"Content-Type":"application/json"}}}'
if [ "$status" = 404 ]; then
    what="channel create"
    request "$what" --json "{\"config_id\":\"$channel\",\"config\":$config}" "$configs"
    # A try that got no answer or a server error can still have made the
    # channel. Only then is a 409 on a later try read as this channel: check it
    # again and update it. A 409 on the first try stays an error.
    if [ "$status" = 409 ] && (( tries > 1 )); then
        log "channel create: HTTP 409 after a retry, so check the channel again"
        check_channel
        if [ "$status" = 200 ]; then
            what="channel update"
            request "$what" --request PUT --json "{\"config\":$config}" "$configs/$channel"
        fi
    fi
else
    what="channel update"
    request "$what" --request PUT --json "{\"config\":$config}" "$configs/$channel"
fi
case "$status" in
    2??) log "$what: done ($detail)" ;;
    *) log "$what: failed ($detail)"; exit 1 ;;
esac
