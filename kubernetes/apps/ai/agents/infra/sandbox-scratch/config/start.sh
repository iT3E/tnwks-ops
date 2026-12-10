#!/bin/sh
# The start of the scratch gateway of task 5.0 (effort 0017).
set -eu
umask 077
gw=/home/node/.config/openshell/gateways/https___openshell.agents-infra.svc.cluster.local_8080/mtls
mkdir -p "$gw"
cp /openshell-tls/ca.crt /openshell-tls/tls.crt /openshell-tls/tls.key "$gw/"
chmod 0600 "$gw"/*
# The bearer value of /tools/invoke on loopback. invoke.mjs reads it here.
od -An -tx1 -N32 /dev/urandom | tr -d ' \n' > /scratch-run/key
# The host workspace. OpenClaw seeds each sandbox that it creates from it, so
# this file on the share shows a seed.
printf 'seeded by OpenClaw from the host workspace\n' > /scratch-ws/HOST-SEED-0017
OPENCLAW_GATEWAY_TOKEN=$(cat /scratch-run/key)
export OPENCLAW_GATEWAY_TOKEN
exec node /app/openclaw.mjs gateway
