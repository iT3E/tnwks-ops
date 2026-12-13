# Manual runbook: the scratch share re-create test (effort 0017, task 5.0)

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

## Safety

- Step 0 refuses unless the sandbox of infra, `oc-1xq4os1q6gv2p7xa`, is listed and is the only sandbox. If step 0 fails, delete only the pod.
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

The pod template of the Job scratch-test-4, with `sleep` as its command and without OPENCLAW_GATEWAY_STARTUP_TRACE.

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
    runAsUser: 10001
    runAsGroup: 10001
    fsGroup: 10001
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
# writable copy of the config.
prep() {
  ST=$W/state-$1
  CFG=$ST/openclaw.json
  BASE=$D/openclaw.json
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

### Step 0: refuse unless the sandbox of infra is the only one

```bash
$R '. /work/rb.sh; ok=yes
for p in $W $WS $HOME /tmp; do o=$(open_dir $p); echo "$p open=$o"; [ -z "$o" ] || ok=no; done
list=$(os sandbox list 2>&1) || ok=no; echo "$list"
printf "%s\n" "$list" | grep -qwF $INFRA || { echo "the sandbox of infra is not listed"; ok=no; }
o=$(others); echo "others=[$(echo $o)]"; [ -z "$o" ] || ok=no
[ -d $SHARE ] || { echo "the scratch share is not mounted"; ok=no; }
if [ $ok = yes ]; then : > $W/owned; echo "step 0 PASS"; else rm -f $W/owned; echo "step 0 FAIL"; fi'
```

Expect: each `open=` is empty; the list shows `oc-1xq4os1q6gv2p7xa`; `others=[]`; then `step 0 PASS`, which writes `/work/owned`.

**PASS:** `step 0 PASS`. **FAIL:** `step 0 FAIL`: stop. There is no `/work/owned`, so C1 refuses to delete; delete only the pod (C4).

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

**PASS:** steps E, 0, 2a, 2, 3, 4, 5, 7 (with 7b, 7c and 7d), 8 and 8c as expected. The proof is 7, 7b and 7c: after `sandbox-reset.sh` made the sandbox again, a new registry found it with the marker and did not seed. 8c shows that OpenClaw does seed a sandbox it creates. OQ-030 closes with this result.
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

### Step C2: on a FAIL, the logs

```bash
$R 'cd /work && for f in turn-*.log stub-*.out explain.err; do [ -f "$f" ] && { echo "== $f"; tail -n 80 "$f"; }; done'
```

### Step C3: the claims of the back end, before the pod goes

The names come from the pod: `/work/made` (steps 3 and 8c) and `/work/deleted` (C1). Nothing is typed by hand, and the loop refuses the name of infra and any other form.

```bash
names=$($R 'cat /work/deleted /work/made 2>/dev/null' | sort -u); echo "names: $(echo $names)"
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
```

Expect: `names:` lists the names of steps 3, 8c and C1, then for each one `persistentvolumeclaim "workspace-default--<name>" deleted`, or `NotFound` when the back end made no claim for it. `REFUSED infra` or `BAD` must never print: if one does, stop and send the output. When step 0 failed, the list is empty and nothing is deleted.

### Step C4: the pod

```bash
$k delete pod scratch-manual
```

### Step C5: the revert

Merge the revert PR. It covers 3044, 3046, 3047, 3048, 3049 and the PR of this runbook.
