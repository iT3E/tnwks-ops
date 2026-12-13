# Manual runbook: the scratch share re-create test (effort 0017, task 5.0)

> **Record, 2026-12-13.** The run of this runbook passed: the owner ran it from main at aea1e361 (PR 3053) at about 21:40 UTC, and OQ-030 is closed (tnwks-coe PR 197). The revert PR that added this note removed the test resources that the steps use: the Kustomizations agents-infra-workspace-scratch, agents-infra-sandbox-scratch, agents-infra-sandbox-scratch-admission, agents-infra-scratch-test-4 and agents-infra-link-test, so also the ConfigMap of scratch-test-4 (step S1), its network policy, and the claim workspace-scratch. The scratch export of deploy/nfs-server (/agents-scratch) and its row in the NFS admission policy stay for a later PR: removing the export restarts the NFS server of the share of infra. The steps below no longer run as written; they stay as the record of the test.

The owner runs this runbook from the host with kubectl (operator role). It replaces the owner runbook of PR 3044 and follows the flow of `scratch-test.sh` at PR 3049, one step at a time, with every output in full. Run every step in your own terminal with kubectl (operator role). It cannot go through the host_call of the agent: kubectl exec is refused there, and the pod manifest is too long for it. The fourth harness run (Job scratch-test-4, PR 3049) stopped at its pre-flight step 2a, before any sandbox existed, and its log kept no error text. That was the last harness run.

## Why the steps changed

- **No HTTP tool calls.** OpenClaw v2026.12.1 builds `ls`, `read` and `write` for agent turns only: src/gateway/tool-resolution.ts L496-550 adds them for the loopback surface, and src/gateway/tools-invoke-shared.ts passes the surface http (L524) and answers 404 `Tool not available` (L549-554). The `invoke.mjs` steps of 3044 would fail the same way. Each phase here is one `openclaw agent --local` turn against `stub-model.mjs` on 127.0.0.1:18790, which asks for `ls` once and then ends the turn. The turn builds the real sandbox tools, so OpenClaw finds or creates the sandbox as in any chat turn.
- **Not in the Deployment sandbox-scratch.** Its emptyDirs are disk directories, mode 0777 with no sticky bit, and OpenClaw refuses such a temp root (src/infra/tmp-openclaw-dir.ts L61-138, PR 3047). The steps run in a pod made by hand from the pod template of the Job scratch-test-4: memory emptyDirs, the scratch share at `/scratch-share`, the ConfigMap of scratch-test-4 at `/scratch`, and the CiliumNetworkPolicy of scratch-test-4 (it selects the same label). The pod only sleeps; each step is one `kubectl exec`.
- **No startup trace.** The `[gateway] startup trace` lines come from the variable OPENCLAW_GATEWAY_STARTUP_TRACE: src/cli/startup-trace.ts reads it at L115 and L150, and L140 prints the line. The Job set it to "1" (test-4/app/job.yaml L58-59). The pod below leaves it out, and `rb.sh` runs every OpenClaw command with `env -u OPENCLAW_GATEWAY_STARTUP_TRACE`. Without it, `[gateway] startup phase: ...` lines may still print for the bootstrap phases (L116-131); they are progress lines, not errors.
- **No cut output.** In scratch-test.sh at 3049, L82 (`short()`, `cut -c1-300`) cut each output to 300 characters, and L297 logged `sandbox explain: $(short "$out")`: with its prefix, the 350-character line. Here each OpenClaw output goes to a file under `/work` and is printed whole.

## What sandbox explain needs

From src/commands/sandbox-explain.ts (v2026.12.1):

- the config (L56, from OPENCLAW_CONFIG_PATH) and a configured agent (L63-71; L65 checks the agent id);
- the session store of the agent under OPENCLAW_STATE_DIR, read read-only in a worker (L85-93). A missing store reads as absent (src/config/sessions/session-entry-read-runtime.ts L219); any other read error is thrown (L176-177);
- no gateway and no OpenShell call: the backend workdir resolver at L140 is a local function.

So the Job pod lacked nothing that explain needs from a gateway or the network, and its config was the copy that `config validate` had just passed. The error was in the part that L82 cut. Step E runs explain first and keeps its whole output.

## What ssh needs

- Each sandbox command of OpenClaw, the ls of a turn included, runs `ssh -F <config> -T -o RequestTTY=no <host> <command>` (src/agents/sandbox/ssh.ts L139-151, OpenClaw v2026.12.1). The config is the output of `openshell sandbox ssh-config <name>`, with `--server <endpoint>` added to its ProxyCommand `openshell ssh-proxy` (extensions/openshell/src/cli.ts L29-46 and L62-79). OpenClaw writes it, mode 0600, to `openclaw-sandbox-ssh-*/config` under its temp root (ssh.ts L186-196, L232-234) and removes that directory after the call (L135-137). It writes nothing else for ssh.
- OpenSSH looks up its own uid in /etc/passwd first, and exits 255 with `No user exists for uid <n>` when there is no entry. The image has node (1000) only, so the pod now runs as 1000:1000 with fsGroup 1000, as deploy/agent (agent/app/deployment.yaml L83-85). The Jobs used 10001, and so did the run of 13 December, whose step 2 failed this way.
- As 1000, ssh and `openshell ssh-proxy` need a writable temp root (/tmp, a memory emptyDir of 640Mi) and the client certificate under `.config/openshell` in the home directory (step S3 copies it there). deploy/agent gives its containers the same two, the volumes tmp and user-config. The pod mounts all of /home/node as a memory emptyDir, so OpenSSH can also make `.ssh` there if it wants one. The ConfigMap (mode 0444) and the certificate secret (0440, group fsGroup) stay readable.
- Each memory emptyDir counts what is written in it against the memory limit of the container (1536Mi). The sizeLimits of the pod add up to 801Mi (home 16Mi, work 128Mi, workspace 16Mi, run 1Mi, tmp 640Mi), so the volumes can never take the whole limit, and the plugin capture writes far less to /tmp than the 512 MiB it checks for.

## What seeds the share

- **The OpenShell supervisor** writes `.openshell-initialized` (`initialized` and a newline: 12 bytes, mode 0600) into the workspace volume on sandbox start, after it copies the /sandbox of the image there, and skips both when the file exists (ai-openshell/openshell, crates/openshell-sandbox/src/main.rs L1743-1777, called at L1686; default branch at d8707611, the deployed version not checked). The sandbox image puts nothing under /sandbox (tnwks-sandbox-image Dockerfile L52-53), so that copy brings no file and the sentinel is its only trace. OpenClaw never reads the file by name.
- **OpenClaw** always seeds a sandbox that it creates (extensions/openshell/src/backend.ts L732-755). A sandbox that it finds is seeded only when each managed root is empty to `ls -A` (L76-80, L718-723, L943-951): any entry, the sentinel included, means no seed. The seed first empties each root over ssh (L837-840, through runRemoteShellScriptInternal, L550-569), then uploads with `openshell sandbox upload` (L600-611).
- So the run of 13 December says nothing about seeding: its seed stopped at its first ssh call, the one that empties the roots, before any upload. In step 7, MARKER-0017 alone makes the root non-empty, so a stale sentinel cannot change that result; what step 7 proves is that OpenClaw finds the sandbox that sandbox-reset.sh made and keeps its files. Step R still empties the share and step 0 refuses a share that is not empty, so each run starts from the same state. The seed of steps 2 and 8c empties the share before its upload, so it removes PRE-0017, the sentinel and MARKER-0017.

## The scratch share and uid 1000

The export of the share squashes every client uid to 10001 (`Squash = All_Squash`, `Anonymous_Uid` and `Anonymous_Gid` 10001: nfs-server/app/configmap.yaml L190-192). So the NFS server checks each request of the pod as 10001, the owner of the root (0700), and fsGroup does not apply to NFS: the pod as 1000 should use the share as the Jobs did as 10001. A reset pod as 10001 with supplementalGroups [1000] and `chgrp 1000` cannot help: the squash drops the extra group, so the server refuses that chgrp, and the export-perms start of deploy/nfs-server sets the root back to 10001:10001 0700 at each restart (nfs-server/app/deployment.yaml L63-65). Step R therefore runs in the runbook pod: it proves write access with a probe file, then empties the share. This access is read from the export, not tried here. If the probe fails, step R gives a fallback as root in deploy/nfs-server.

## Safety

- Step 0 refuses unless the sandbox of infra, `oc-1xq4os1q6gv2p7xa`, is listed and is the only sandbox. If step 0 fails, delete only the pod.
- Steps R and C1b empty only the scratch share, and only when the sandbox of infra is listed and no other sandbox exists. Step 0 also refuses a share that is not empty.
- Each sandbox delete goes through `sandbox-reset.sh`, which refuses the name of infra and any name not of the form `oc-<16 base36>`. No step passes the name of infra, or its claim, to a command.
- Nothing in Git changes. The pod is not a Job: it ends by itself after 3 hours (activeDeadlineSeconds). Deleting the pod deletes no sandbox.
- Run it before the revert PR merges: the ConfigMap and the network policy of scratch-test-4 go with that PR.

## Conventions

Use bash on the host. Set once:

```bash
k="kubectl -n agents-infra"
R="$k exec scratch-manual -c test -- sh -c"
```

Each step runs `$R '. /work/rb.sh; ...'`. When a step prints anything other than its expected output, stop, keep the pod, and send the whole output of that step.

## Setup

### Step S1: the ConfigMap of scratch-test-4

```bash
CM=$($k get configmap -o name | sed -n 's#^configmap/\(scratch-test-4-.*\)$#\1#p'); echo "$CM"
```

Expect: one name, the one `scratch-test-4-<hash>` ConfigMap. The hash changes with each build, so this command finds it; do not type it. **FAIL:** none or more than one: stop.

### Step S2: the pod

The pod template of the Job scratch-test-4, with `sleep` as its command and without OPENCLAW_GATEWAY_STARTUP_TRACE. It runs as uid 1000, not 10001 as the Job did (see "What ssh needs").

```bash
$k apply -f - <<EOF
apiVersion: v1
kind: Pod
metadata:
  name: scratch-manual
  labels:
    app.kubernetes.io/name: scratch-test-4
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  enableServiceLinks: false
  securityContext:
    runAsNonRoot: true
    # uid 1000, as deploy/agent (agent/app/deployment.yaml L83-85). OpenClaw
    # runs ssh for each sandbox command (src/agents/sandbox/ssh.ts L139-151),
    # and OpenSSH exits 255 with "No user exists for uid" when its uid is not
    # in /etc/passwd. The image has node (1000) only.
    runAsUser: 1000
    runAsGroup: 1000
    fsGroup: 1000
    seccompProfile:
      type: RuntimeDefault
  containers:
  - name: test
    image: ghcr.io/it3e/tnwks-agent-image:0.20.0@sha256:cbbb9c9fe101137e48f85538ed8b893249addf69087fb766b3f434f54b447d3c
    imagePullPolicy: IfNotPresent
    command:
    - sleep
    - '10800'
    env:
    - name: HOME
      value: /home/node
    - name: OPENCLAW_CONFIG_PATH
      value: /scratch/openclaw.json
    - name: OPENCLAW_CONFIG_READONLY
      value: '1'
    - name: OPENCLAW_NO_AUTO_UPDATE
      value: '1'
    - name: DO_NOT_TRACK
      value: '1'
    - name: OPENCLAW_OFFLINE
      value: '1'
    - name: OPENSHELL_GATEWAY_ENDPOINT
      value: https://openshell.agents-infra.svc.cluster.local:8080
    - name: OPENSHELL_FROM
      value: ghcr.io/it3e/tnwks-sandbox-image:0.1.0@sha256:260f72bb4d05ff72dfbf5e4187ed9d584555482f446f56ea184389ddc2a3017f
    - name: OPENSHELL_POLICY
      value: /scratch/sandbox-policy.yaml
    - name: OPENSHELL_PROVIDERS
      value: ''
    resources:
      requests:
        cpu: 50m
        memory: 256Mi
      limits:
        memory: 1536Mi
    securityContext:
      allowPrivilegeEscalation: false
      readOnlyRootFilesystem: true
      capabilities:
        drop:
        - ALL
    volumeMounts:
    - name: files
      mountPath: /scratch
      readOnly: true
    - name: openshell-tls
      mountPath: /openshell-tls
      readOnly: true
    - name: share
      mountPath: /scratch-share
    - name: home
      mountPath: /home/node
    - name: work
      mountPath: /work
    - name: workspace
      mountPath: /scratch-ws
    - name: run
      mountPath: /scratch-run
    - name: tmp
      mountPath: /tmp
  volumes:
  - name: files
    configMap:
      name: ${CM}
      defaultMode: 292
  - name: openshell-tls
    secret:
      secretName: openshell-client-tls
      defaultMode: 288
  - name: share
    persistentVolumeClaim:
      claimName: workspace-scratch
  - name: home
    emptyDir:
      medium: Memory
      sizeLimit: 16Mi
  - name: work
    emptyDir:
      medium: Memory
      sizeLimit: 128Mi
  - name: workspace
    emptyDir:
      medium: Memory
      sizeLimit: 16Mi
  - name: run
    emptyDir:
      medium: Memory
      sizeLimit: 1Mi
  - name: tmp
    # OpenClaw needs at least 512 MiB free where it captures plugin sources
    # (src/plugins/plugin-source-capture-path.ts L40-47, called at L54-55); a
    # memory emptyDir uses RAM only for what is written, and the capture is the
    # small plugin source, so the memory limit of 1536Mi holds.
    emptyDir:
      medium: Memory
      sizeLimit: 640Mi
  activeDeadlineSeconds: 10800
EOF
$k wait --for=condition=Ready pod/scratch-manual --timeout=300s
```

Expect: `pod/scratch-manual created` and `pod/scratch-manual condition met`.

### Step S3: the helpers

```bash
$k exec -i scratch-manual -c test -- sh -c 'cat > /work/rb.sh' <<'EOF'
# rb.sh: the helpers of the manual scratch runbook (effort 0017, task 5.0).
# Each step sources it: . /work/rb.sh
INFRA=oc-1xq4os1q6gv2p7xa
D=/scratch
SHARE=/scratch-share
W=/work
WS=/scratch-ws
APP=/app/openclaw.mjs
umask 077
# open_dir, cfg_diff and cfg_patch, unchanged from scratch-test.sh (PR 3049):
# each range ends before the next function that the file defines.
sed -n -e '/^open_dir() {/,/^valid() {/{/^valid() {/!p;}' -e '/^cfg_diff() {/,/^stub_start() {/{/^stub_start() {/!p;}' \
  "$D/scratch-test.sh" > "$W/fn.sh"
. "$W/fn.sh"
# Every OpenClaw command: the config and state of the phase, no read-only
# flag, and no startup trace lines (OPENCLAW_GATEWAY_STARTUP_TRACE unset).
oc() {
  env -u OPENCLAW_GATEWAY_STARTUP_TRACE -u OPENCLAW_CONFIG_READONLY \
    OPENCLAW_CONFIG_PATH="$CFG" OPENCLAW_STATE_DIR="$ST" XDG_CACHE_HOME="$ST/.cache" \
    node "$APP" "$@"
}
os() { openshell --gateway-endpoint "$OPENSHELL_GATEWAY_ENDPOINT" "$@"; }
# The sandbox names on the OpenShell gateway other than the one of infra.
others() { os sandbox list 2>&1 | grep -oE 'oc-[0-9a-z]+' | sort -u | grep -vx "$INFRA"; }
# One name of the form oc-<16 base36>, not the one of infra; a value of more
# than one line is refused.
valid() {
  [ "$1" != "$INFRA" ] && [ "$(printf '%s\n' "$1" | wc -l)" -eq 1 ] && printf '%s\n' "$1" | grep -Eqx 'oc-[0-9a-z]{16}'
}
# Empties the scratch share (steps R and C1b). Refuses unless the sandbox of
# infra is listed and no other sandbox exists, and first proves with a probe
# file that this uid may write the share. find -mindepth 1 never removes the
# root of the share.
share_reset() {
  case $SHARE in /scratch-share) ;; *) echo "REFUSED: SHARE=$SHARE"; return 1 ;; esac
  [ -d "$SHARE" ] || { echo "REFUSED: $SHARE is not a directory"; return 1; }
  os sandbox list 2>&1 | grep -qwF "$INFRA" || { echo "REFUSED: the sandbox of infra is not listed"; return 1; }
  o=$(others)
  [ -z "$o" ] || { echo "REFUSED: a scratch sandbox exists: $(echo $o)"; return 1; }
  echo "uid=$(id -u) gid=$(id -g) groups=$(id -G)"
  echo "before: [$(ls -A "$SHARE" | tr '\n' ' ')]"
  if printf 'probe\n' > "$SHARE/.rb-probe" && rm -f "$SHARE/.rb-probe"; then
    echo "the share is writable"
  else
    echo "SHARE NOT WRITABLE as uid $(id -u): see step R"
    return 1
  fi
  find "$SHARE" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
  echo "after: [$(ls -A "$SHARE" | tr '\n' ' ')]"
}
# The client certificate of OpenShell where its CLI reads it, and the seed
# file of phase a in the host workspace.
setup() {
  m=$HOME/.config/openshell/gateways/https___openshell.agents-infra.svc.cluster.local_8080/mtls
  mkdir -p "$m" "$WS" || return 1
  cp /openshell-tls/ca.crt /openshell-tls/tls.crt /openshell-tls/tls.key "$m/" && chmod 0600 "$m"/* || return 1
  printf 'seeded by OpenClaw from the host workspace, phase a\n' > "$WS/HOST-SEED-0017"
  echo "setup ok; host workspace: $(ls "$WS" | tr '\n' ' ')"
}
# Phase $1: its own state directory (an empty sandbox registry) and its own
# writable copy of the config. A state directory left by an earlier try of
# the same step is cleared, so each turn starts on an empty registry.
prep() {
  ST=$W/state-$1
  CFG=$ST/openclaw.json
  BASE=$D/openclaw.json
  if [ -e "$ST" ]; then rm -rf "$ST" && echo "prep: cleared the old $ST"; fi
  mkdir -p "$ST"
  cp "$D/openclaw.json" "$CFG" && chmod 0600 "$CFG"
}
# One agent turn of phase $1 (after prep) against stub-model.mjs on loopback.
# Prints the exit code, the replies of the stub, the tools it was offered, the
# ls result and the config diff; on a failed turn, the last 40 stderr lines.
turn() {
  L=$W/stub-$1.jsonl
  : > "$L"
  STUB_LOG=$L STUB_PORT=18790 node "$D/stub-model.mjs" > "$W/stub-$1.out" 2>&1 &
  sp=$!
  up=no
  for _ in $(seq 1 30); do
    if node -e 'fetch("http://127.0.0.1:18790/health").then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))' 2>/dev/null; then
      up=yes
      break
    fi
    sleep 1
  done
  echo "stub up=$up"
  to=
  command -v timeout > /dev/null 2>&1 && to="timeout 540"
  $to env -u OPENCLAW_GATEWAY_STARTUP_TRACE -u OPENCLAW_CONFIG_READONLY \
    OPENCLAW_CONFIG_PATH="$CFG" OPENCLAW_STATE_DIR="$ST" XDG_CACHE_HOME="$ST/.cache" \
    node "$APP" agent --local --agent scratch --session-id "t50-$1" \
    --message "List the workspace root with the ls tool." --json > "$W/turn-$1.json" 2> "$W/turn-$1.log"
  rc=$?
  echo "turn-$1 exit=$rc"
  kill "$sp" 2>/dev/null
  wait "$sp" 2>/dev/null
  echo "replies: $(grep -o '"reply":"[a-z-]*"' "$L" | cut -d'"' -f4 | tr '\n' ' ')"
  echo "tools offered: $(head -n 1 "$L" | grep -o '"tools":\[[^]]*\]')"
  echo "ls result:"
  # The first tool result of the stub log, read as JSON, and decoded once more
  # when it is itself a JSON string (the ls result is one, with \" and \n).
  node -e 'const rows=require("fs").readFileSync(process.argv[1],"utf8").split("\n").map((l)=>{try{return JSON.parse(l)}catch{return null}});const r=rows.find((x)=>x&&x.toolResult!=null);let v=r?r.toolResult:"";if(typeof v==="string"){try{const p=JSON.parse(v);if(typeof p==="string")v=p}catch{}}else{v=JSON.stringify(v)}console.log(v)' "$L"
  echo "config-diff-$1: $(cfg_diff "$BASE" "$CFG" 2>&1 | head -n 1)"
  if [ "$rc" != 0 ]; then
    echo "turn-$1 stderr, the last 40 lines:"
    tail -n 40 "$W/turn-$1.log"
  fi
}
# Step 2a: a turn with the sandbox off on a workspace of its own.
preflight() {
  if [ -r "${OPENSHELL_POLICY:-}" ]; then echo "OPENSHELL_POLICY ok"; else echo "OPENSHELL_POLICY MISSING"; fi
  if [ -n "${OPENSHELL_FROM:-}" ]; then echo "OPENSHELL_FROM ok"; else echo "OPENSHELL_FROM MISSING"; fi
  mkdir -p "$W/pre-ws"
  printf 'pre-flight\n' > "$W/pre-ws/PREFLIGHT-0017"
  prep pre
  cfg_patch "$D/openclaw.json" "$CFG" '{"agents":{"defaults":{"workspace":"'"$W"'/pre-ws","sandbox":{"mode":"off"}},"entries":{"scratch":{"workspace":"'"$W"'/pre-ws"}}}}' ||
    { echo "cfg_patch failed"; return 1; }
  cp "$CFG" "$ST/base.json"
  BASE=$ST/base.json
  turn pre
}
EOF
$R '. /work/rb.sh; setup'
```

Expect: `setup ok; host workspace: HOST-SEED-0017`.

## Test

### Step E: sandbox explain, first

```bash
$R '. /work/rb.sh; prep check
oc config validate > $W/validate.out 2>&1; echo "validate exit=$?"
oc sandbox explain --agent scratch --json > $W/explain.out 2> $W/explain.err; echo "explain exit=$?"
echo "-- explain stdout"; cat $W/explain.out
echo "-- explain stderr"; cat $W/explain.err'
```

Expect: `validate exit=0`, `explain exit=0`, and a JSON object for the agent `scratch` (sandbox mode `all`, backend `openshell`) on stdout. On stderr there is no `[gateway] startup trace` line. `[gateway] startup phase: ...` lines may still appear: they are bootstrap progress lines (src/cli/startup-trace.ts L116-131), not errors, and are fine to ignore.

**PASS:** both exits 0. **FAIL:** stop here; nothing touched OpenShell yet. Send the whole output of this step and of `$R 'cat /work/validate.out'`, then delete the pod (C4). Known cause: `plugin load failed: openshell: Error: Plugin source capture refused: <n> bytes available at /tmp; at least 512 MiB required.` OpenClaw checks for 512 MiB free where it captures plugin sources (src/plugins/plugin-source-capture-path.ts L40-47), and the `tmp` emptyDir of the pod is too small: check that its sizeLimit in step S2 is 640Mi.

### Step R: empty the scratch share

```bash
$R '. /work/rb.sh; share_reset'
```

Expect: `uid=1000 gid=1000`, the `before:` list (a stale `.openshell-initialized` or `PRE-0017` of an earlier run is fine), `the share is writable`, and `after: []`.

**PASS:** `after: []`. **FAIL:** `REFUSED: ...`: stop; nothing was deleted. A scratch sandbox still exists (go to C1), or the sandbox of infra is not listed. `SHARE NOT WRITABLE`: stop and send the output. The fallback, as root on the NFS server side, and only when step 0 would show `others=[]`:

```bash
kubectl -n storage exec deploy/nfs-server -c nfs-server -- sh -c 'find /agents-scratch -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + && ls -lan /agents-scratch'
```

The export squashes each client to 10001, the owner of the root, so the fallback only empties the share and leaves the owner and mode of the root as they are. The fallback was not run here.

### Step 0: refuse unless the sandbox of infra is the only one and the share is empty

```bash
$R '. /work/rb.sh; ok=yes
for p in $W $WS $HOME /tmp; do o=$(open_dir $p); echo "$p open=$o"; [ -z "$o" ] || ok=no; done
list=$(os sandbox list 2>&1) || ok=no; echo "$list"
printf "%s\n" "$list" | grep -qwF $INFRA || { echo "the sandbox of infra is not listed"; ok=no; }
o=$(others); echo "others=[$(echo $o)]"; [ -z "$o" ] || ok=no
[ -d $SHARE ] || { echo "the scratch share is not mounted"; ok=no; }
s=$(ls -A $SHARE 2>&1); echo "share=[$(echo $s)]"; [ -z "$s" ] || { echo "the scratch share is not empty: run step R first"; ok=no; }
if [ $ok = yes ]; then : > $W/owned; echo "step 0 PASS"; else rm -f $W/owned; echo "step 0 FAIL"; fi'
```

Expect: each `open=` is empty; the list shows `oc-1xq4os1q6gv2p7xa`; `others=[]`; `share=[]`; then `step 0 PASS`, which writes `/work/owned`.

**PASS:** `step 0 PASS`. **FAIL:** `step 0 FAIL`: stop. When the only reason is `the scratch share is not empty`, run step R, then step 0 again. There is no `/work/owned`, so C1 refuses to delete; delete only the pod (C4).

### Step 1: the create branch of the OpenShell CLI

```bash
$R '. /work/rb.sh
os sandbox create --help | grep -E "^[[:space:]]*--detach([[:space:]]|\$)" || echo NO-DETACH'
```

Expect: a `--detach` line (branch `detach`) or `NO-DETACH` (branch `true`).

Write the branch down; step 5 must report the same one. No FAIL here.

### Step 2a: pre-flight, before any sandbox exists

```bash
$R '. /work/rb.sh; preflight
echo "others=[$(others | tr "\n" " ")]"'
```

Expect: `OPENSHELL_POLICY ok`, `OPENSHELL_FROM ok`, `stub up=yes`, `turn-pre exit=0`, `replies: ls done`, `ls` among the tools offered, `PREFLIGHT-0017` in the ls result, `config-diff-pre: none` (or `meta.*` keys only), `others=[]`.

**PASS:** the exit is 0, the replies are `ls done`, the ls result shows `PREFLIGHT-0017`, and `others=[]`. **FAIL:** stop; no sandbox was made. Send the output and `$R 'cat /work/turn-pre.log /work/stub-pre.out'`. If `others` names a sandbox, go to C1.

### Step 2: turn a: OpenClaw creates the scratch sandbox and seeds it

```bash
$R '. /work/rb.sh
printf "pre\n" > $SHARE/PRE-0017
prep a; turn a
echo "others=[$(others | tr "\n" " ")]"
ls -la $SHARE'
```

Expect: `turn-a exit=0`, `replies: ls done`, `HOST-SEED-0017` in the ls result and in the listing of the share, and one name in `others`. `PRE-0017` kept or removed: write it down (information only).

**PASS:** all of these. **FAIL:** go to C1.

### Step 3: the name of the scratch sandbox

```bash
$R '. /work/rb.sh
others > $W/N; N=$(cat $W/N); cat $W/N >> $W/made
if valid "$N"; then echo "N=$N"; else echo "NOT ONE NAME: $(tr "\n" " " < $W/N)"; fi
ls -l $SHARE/HOST-SEED-0017'
```

Expect: `N=oc-<16 base36>`, and `HOST-SEED-0017` on the share. Later steps read the name from `/work/N`; `/work/made` keeps each name for C3.

**FAIL:** `NOT ONE NAME`: go to C1.

### Step 4: the marker and a note on the share, and their sums

```bash
$R '. /work/rb.sh; umask 022
printf "0017 marker" > $SHARE/MARKER-0017 && mkdir -p $SHARE/notes && printf "0017 note" > $SHARE/notes/a.md &&
  (cd $SHARE && sha256sum MARKER-0017 notes/a.md) > $W/sums && cat $W/sums'
```

Expect: two sums, for `MARKER-0017` and `notes/a.md`.

**FAIL:** an error: go to C1.

### Step 5: sandbox-reset.sh deletes the sandbox and creates it again

```bash
$R '. /work/rb.sh; N=$(cat $W/N)
valid "$N" && sh $D/sandbox-reset.sh "$N"; echo "reset exit=$?"'
```

Expect: the script ends with `created again, branch <detach|true>`, then `reset exit=0`.

**PASS:** exit 0 and the branch of step 1. **FAIL:** go to C1.

### Step 6: the seed file of phase b

```bash
$R '. /work/rb.sh
printf "seeded by OpenClaw from the host workspace, phase b\n" > $WS/HOST-SEED-B-0017; ls $WS'
```

Expect: `HOST-SEED-0017 HOST-SEED-B-0017`. A seed in phase b would copy `HOST-SEED-B-0017` to the share.

No FAIL here.

### Step 7: turn b, on an empty registry: OpenClaw finds the sandbox and does not seed

```bash
$R '. /work/rb.sh; N=$(cat $W/N)
prep b; turn b
echo "7b HOST-SEED-B-0017 on the share: $(ls $SHARE/HOST-SEED-B-0017 2>/dev/null || echo absent)"
echo "7b note: $(cat $SHARE/notes/a.md)"
(cd $SHARE && sha256sum -c $W/sums)
echo "7d N=$N"; echo "others=[$(others | tr "\n" " ")]"
echo "7e seed lines: $(grep -ci seed $W/turn-b.log)"'
```

Expect: `turn-b exit=0`, `replies: ls done`, `MARKER-0017` in the ls result (7); `absent` and `7b note: 0017 note` (7b); `MARKER-0017: OK` and `notes/a.md: OK` (7c); `others=[<N>]` (7d). 7e is extra evidence only.

**PASS:** 7, 7b, 7c and 7d. They are the proof of the test. **FAIL:** go to C1.

### Step 8: delete the sandbox with sandbox-reset.sh

```bash
$R '. /work/rb.sh; N=$(cat $W/N)
valid "$N" && sh $D/sandbox-reset.sh delete "$N"; echo "delete exit=$?"
echo "others=[$(others | tr "\n" " ")]"'
```

Expect: `delete exit=0` and `others=[]`.

**FAIL:** go to C1.

### Step 8c: turn c, the negative control: OpenClaw creates the sandbox and seeds

```bash
$R '. /work/rb.sh
printf "seeded by OpenClaw from the host workspace, phase c\n" > $WS/HOST-SEED-C-0017
prep c; turn c
others > $W/N; N=$(cat $W/N); cat $W/N >> $W/made
if valid "$N"; then echo "N=$N"; else echo "NOT ONE NAME: $(tr "\n" " " < $W/N)"; fi
ls -la $SHARE'
```

Expect: `turn-c exit=0`, `replies: ls done`, `HOST-SEED-C-0017` in the ls result and on the share, and `N=oc-<16 base36>` (it may differ from step 3). `MARKER-0017` kept or removed: information only.

**PASS:** `HOST-SEED-C-0017` on the share and one name. **FAIL:** no `HOST-SEED-C-0017`: the control failed, and the test proves nothing. `NOT ONE NAME`: go to C1.

## Result

**PASS:** steps E, R, 0, 2a, 2, 3, 4, 5, 7 (with 7b, 7c and 7d), 8 and 8c as expected. The proof is 7, 7b and 7c: after `sandbox-reset.sh` made the sandbox again, a new registry found it with the marker and did not seed. 8c shows that OpenClaw does seed a sandbox it creates. OQ-030 closes with this result.
**FAIL:** any other result. OQ-030 stays open, the phase 3 PR stays blocked, and the output goes to the owner.

## Cleanup

### Step C1: delete each scratch sandbox (refused unless step 0 passed)

```bash
$R '. /work/rb.sh
[ -f $W/owned ] || { echo "REFUSED: step 0 did not pass, so this run deletes no sandbox"; exit 1; }
for s in $(others); do
  if valid "$s"; then sh $D/sandbox-reset.sh delete "$s"; echo "deleted=$s exit=$?"; echo "$s" >> $W/deleted; else echo "not deleted, not oc-<16 base36>: $s"; fi
done
echo "others=[$(others | tr "\n" " ")]"'
```

Expect: one `deleted=<name> exit=0` for each scratch sandbox, then `others=[]`. The names go to `/work/deleted` for C3. Without `/work/owned` (step 0 did not pass) it prints `REFUSED` and deletes nothing.

### Step C1b: empty the scratch share

```bash
$R '. /work/rb.sh
[ -f $W/owned ] || { echo "REFUSED: step 0 did not pass"; exit 1; }
share_reset'
```

Expect: the `before:` list (what the run left: `HOST-SEED-*`, `PRE-0017`, `notes`, `.openshell-initialized`), then `after: []`. It refuses as long as a scratch sandbox exists: run C1 first.

### Step C2: on a FAIL, the logs

```bash
$R 'cd /work && for f in turn-*.log stub-*.out explain.err; do [ -f "$f" ] && { echo "== $f"; tail -n 80 "$f"; }; done'
```

### Step C3: the claims of the back end, before the pod goes

The names come from the pod: `/work/made` (steps 3 and 8c) and `/work/deleted` (C1). Nothing is typed by hand, and the loop refuses the name of infra and any other form.

```bash
if $R 'test -f /work/owned'; then
  names=$($R 'cat /work/deleted /work/made 2>/dev/null; true' | sort -u); echo "names: $(echo $names)"
  [ -n "$names" ] || echo "WARNING: /work/made and /work/deleted name no sandbox, so no claim is deleted"
  for n in $names; do
    case $n in
      oc-1xq4os1q6gv2p7xa) echo "REFUSED infra" ;;
      oc-[0-9a-z]*)
        if [ ${#n} -eq 19 ] && printf '%s\n' "$n" | grep -Eqx 'oc-[0-9a-z]{16}'; then
          $k delete pvc "workspace-default--$n"
        else
          echo "BAD $n"
        fi ;;
      *) echo "BAD $n" ;;
    esac
  done
else
  echo "REFUSED: step 0 did not pass (no /work/owned), so no claim is deleted"
fi
```

Expect: `names:` lists the names of steps 3, 8c and C1, then for each one `persistentvolumeclaim "workspace-default--<name>" deleted`, or `NotFound` when the back end made no claim for it. `REFUSED infra` or `BAD` must never print: if one does, stop and send the output. When step 0 did not pass, it prints `REFUSED` and deletes nothing; when the two files name no sandbox, it prints `WARNING` and deletes nothing.

### Step C4: the pod

```bash
$k delete pod scratch-manual
```

### Step C5: the revert

Merge the revert PR. It covers 3044, 3046, 3047, 3048, 3049 and the PR of this runbook.
