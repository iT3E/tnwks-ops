# The seal

The seal is one tool of the infra agent. It encrypts a value into the SOPS
files of a target and never shows it (effort 0012 of tnwks-coe). The plugin is
in the agent image ([iT3E/tnwks-agent-image](https://github.com/iT3E/tnwks-agent-image),
"The seal plugin").

## The session

A target with a KMS recipient needs an AWS session that may encrypt with the
SOPS key. The CronJob `seal-session` in `agents-infra` gets it each 15 minutes
(`kubernetes/apps/ai/agents/infra/seal-session`):

```
certificate (CN homelab-wsl-agents-infra-seal)
  -> Roles Anywhere, 15 minutes: tnwks-rolesanywhere-sops-seal (sts:AssumeRole only)
  -> AssumeRole, 1 hour: iam-role-sops-seal (kms:Encrypt and kms:DescribeKey)
  -> Secret seal-session, key credentials (an AWS shared credentials file)
```

| Fact | Value |
| --- | --- |
| Life of the session | One hour, the limit of AWS for a role that a role assumes |
| Time between two runs | 15 minutes, so the Secret holds a session with 45 minutes left. Two failed runs in a row still leave 15 minutes |
| Who reads it | The container `agent` of the agent pod, at `/var/run/seal-session/credentials`. No other container and no sandbox |
| With no Secret or no session | The agent runs. A seal of a target with a KMS recipient fails, and no file is made |
| A failed run | `seal-session result=failed reason=...` in the log, and the alert `AgentPlatformCronJobFailed` |

The Secret has `reloader.stakater.com/ignore`, so a new session does not
restart the agent. sops reads the file at each seal.

### Turn on the session

The CronJob is suspended until both of these exist, and the AI board shows it as
suspended:

- **The profile.** After the apply of the role in `environments/prod/aws`, its
  output `rolesanywhere_sops_seal_profile_arn` goes into
  `kubernetes/clusters/wsl/cluster-settings.yaml` as `RA_SOPS_SEAL_PROFILE_ARN`.
- **The certificate.** The owner makes it at the workstation, in the root of
  this repository. No value shows on the screen:

  ```bash
  CN=homelab-wsl-agents-infra-seal
  F=kubernetes/apps/ai/agents/infra/seal-session/app/secret-certificate.sops.yaml
  T=$(mktemp -d)
  infrastructure/terraform/environments/prod/aws/rolesanywhere/issue-cert.sh "$CN" "$T" 365
  kubectl create secret generic seal-session-certificate --namespace agents-infra \
    --from-file=tls.crt="$T/$CN.pem" --from-file=tls.key="$T/$CN.key" --dry-run=client -o yaml |
    bin/sops encrypt --filename-override "$F" --input-type yaml --output-type yaml > "$F"
  rm -rf "$T"
  grep -c '^ *tls.*: ENC\[' "$F"   # 2: both values are encrypted
  ```

One change then adds the profile, the certificate with its line in
`seal-session/app/kustomization.yaml`, and `suspend: false`. After the merge:

```bash
kubectl -n agents-infra create job --from=cronjob/seal-session seal-session-now
kubectl -n agents-infra logs job/seal-session-now   # seal-session result=ok expires=...
```

The certificate ends after 365 days. Each good run logs the days that are left.
Renew it with the same commands.

To turn the session off, set `suspend: true`. To revoke it, take the CN out of
`rolesanywhere_seal` in `environments/prod/aws/main.tf` and apply.

## The targets

`kubernetes/apps/ai/agents/infra/agent/config/seal-targets.yaml` is the list of
what the seal can write: for each target the paths, the Kubernetes Secret, the
data key and the recipients. The agent names a target and nothing else. The
file is in the hard tier of the merge check, so the owner merges each change.

`observability/tests/test_seal_targets.py` compares the recipients of each copy
with the first rule of `.sops.yaml` that matches its path, and fails on any
difference. The recipients stand at the target, or at each copy when the copies
fall under different rules. A change of a recipient in `.sops.yaml` changes the list in the same
pull request.

| Target | Value | Copies |
| --- | --- | --- |
| `dummy-marker` | A random marker for the build checks, of the domain `test`: each call for it waits for a card of the owner. No kustomization applies its file | One |
| `bridge-key-infra` | The key of infra at the model bridge, made by the seal: 64 hex characters | Two: LiteLLM and the model bridge |
| `govee2mqtt-api-key` | The key of the Govee cloud API, typed by the owner | One: govee2mqtt |
| `govee2mqtt-mqtt-password` | The password of the user `govee` at the MQTT broker, made by the seal: 64 hex characters | Two: govee2mqtt and mosquitto |
| `openai-cost-admin-key` | The admin key of the OpenAI organization, typed by the owner | One: the job `openai-cost` |
| `postgres-ski-planner` | The login of the ski planner at its database: the role `ski_planner` and a password made by the seal, 64 hex characters | Two: the namespaces `databases` and `ski-planner` |
| `model-key-ski-planner` | The key of the ski planner at LiteLLM, typed by the owner. It must start with `sk-` | Two: LiteLLM and the ski planner |

A target needs a file of its own for each copy, because a seal writes the whole
file. So a value that shares a file with others, such as the model key of an
agent, gets a file of its own first.

A `rotate` of `bridge-key-infra` writes both files in one commit. After the
merge LiteLLM and the model bridge restart, and between the two restarts a model
call of infra can fail. To go back, revert the commit.

The two targets of govee2mqtt are of the domain `home-automation`, so each call
for them waits for a card of the owner, a `rotate` too. Their recipients are the
Flux apps keys, not the Flux class keys. A `rotate` of
`govee2mqtt-mqtt-password` restarts govee2mqtt and mosquitto after the merge, and
the other MQTT clients connect again.

### A database login

A made target with a `username` gives a Secret of the type
`kubernetes.io/basic-auth` with the keys `username` and `password`, as
CloudNativePG reads it. The username is in the list and is public. The seal makes
the password, the same in all copies. The seal plugin of the agent image must
know the field (0.40.0 or newer). An older image refuses the whole list, and with
it each seal, so the image goes live first, or in the same rollout as the list.

`postgres-ski-planner` is of the domain `ski-planner`: each call for it waits for a
card of the owner, a `rotate` too. The copy in `databases` has the Flux class keys and
the copy of the app has the Flux apps keys. Both hold the same password, so each
of these keys opens it. The seal writes no label, so the `kustomization.yaml` of
`db/` adds `cnpg.io/reload`. After the merge of a `rotate`, CloudNativePG sets the new
password, and the app needs a restart to read it. Between the two a new
connection can fail.

### The model key of the ski planner

`model-key-ski-planner` is of the domain `ski-planner`: each call for it waits for a
card of the owner. The owner types one value, and the seal writes it into both
files. The copy of LiteLLM has the Flux class keys and the copy of the app has the
Flux apps keys, so each of these keys opens the value.

The value must start with `sk-`. The seal does not check that: it refuses only an
empty value and one over 64 KiB. LiteLLM refuses a key with another start, and the
container `ensure-keys` then writes a line with `ERROR` and
`LiteLLM Virtual Key must start with 'sk-'`. That line shows the first four and the
last four characters of the refused value, so type a new value, not the same one
with the prefix in front.

## The way of a seal

1. The plugin runs in the Gateway container. It gets the value from the store
   of OpenClaw, encrypts it with the public keys of the target, and writes the
   files to `seal-outbox/<request id>/` in the workspace.
2. It tells the write guard the digest of each file, on port 8081 with a bearer
   ([write-guard.md](write-guard.md#the-seal-record)). Only the Gateway pod
   reaches that port. On a refusal the plugin removes the files.
3. The agent commits the files with the trailer `Seal-Request: <request id>`, and
   the owner merges.

### The masked prompt

The infra agent asks for a value with the OpenClaw tool `secrets`, action
`request` and the entry name `SEAL_<TARGET>`. The owner types the value into a
masked prompt, and the Gateway puts it into the store. The agent gets the name
of the entry, not the value. A request waits 15 minutes, and it ends with the
turn of the agent. The agent then calls `seal` with that entry. After a good
seal the plugin deletes the entry.

Only the infra agent has the tool. A subagent does not get it.

### The rewrite of the store table

The purge of OpenClaw removes the row of a deleted entry. The CronJob
`store-rewrite` in `agents-infra`
(`kubernetes/apps/ai/agents/infra/db/store-rewrite`) then runs `VACUUM FULL` on
the table `secret_store_entries`, so the table gets new files with its live rows
only. It runs each day at 01:10 UTC, before the base backup of 01:30.

The table is locked while it is written. The job waits at most 2 seconds for the
lock, and each statement ends after 20 seconds at most. The Job tries again up to
three times.

| Line in the log | Meaning |
| --- | --- |
| `store-rewrite result=ok tables=1` | The table has new files |
| `reason=lock-timeout` | Another session held the table |
| `reason=statement-timeout` | The rewrite took more than 20 seconds |
| `reason=dead-rows` | An older transaction still needs a deleted row, so the new files hold it too |
| `reason=no-table` | The database has no such table, or another role owns it |
| `reason=psql-exit-2` | No connection to the database |

A failed Job fires `AgentPlatformCronJobFailed`. The next run is on the next day.

### The bearer

The Secret `write-guard-seal-token`, key `SEAL_TOKEN`, is in the guard and in the
Gateway container. Without it both start, and the guard refuses each seal. The
owner makes it at the workstation, in the root of this repository. No value
shows on the screen:

```bash
F=kubernetes/apps/ai/agents/infra/write-guard/app/secret-seal-token.sops.yaml
openssl rand -hex 32 | tr -d '\n' |
  kubectl create secret generic write-guard-seal-token --namespace agents-infra \
    --from-file=SEAL_TOKEN=/dev/stdin --dry-run=client -o yaml |
  bin/sops encrypt --filename-override "$F" --input-type yaml --output-type yaml > "$F"
grep -c '^ *SEAL_TOKEN: ENC\[' "$F"   # 1: the value is encrypted
```

Its line is in `write-guard/app/kustomization.yaml`. The same commands make a new
bearer.

### The first file of a target

A target has no file at first, and the guard refuses `seal` and `rotate` for a
path that is not on the default branch. So the first call is `create`, and it
waits for a card of the owner, whatever `card` says. The target must be in the
list on the default branch first. For the dummy target:

1. The owner puts a random marker into the store entry `SEAL_DUMMY_MARKER`.
2. The agent calls `seal` with the action `create`, the target `dummy-marker` and
   that entry, in a turn that the owner started.
3. The card shows in the session that asked (`approvals.plugin`, mode
   `session`): the Control UI for a web turn, the Telegram direct chat for a
   Telegram turn. It offers allow once and deny, for 10 minutes. A web card needs
   a connected Control UI. A scheduled run gets no card, and the call fails.
4. After the approval, the agent opens a pull request with the file.

## The drill with the owner keys

The owner runs it once a year at the workstation, and after each use of the
owner keys in an emergency. It uses the bridge key of `infra`: one value, two
files, and one consumer. No step prints a value.

1. The age key alone opens the file.
2. The AWS key alone opens the file.
3. A new value goes in the two files. After the merge, LiteLLM and the model
   bridge restart by themselves, and a model call of the infra agent passes.
   To go back, revert the commit.

```bash
(
  set +x -euo pipefail
  cd "$(git rev-parse --show-toplevel)"
  A=kubernetes/apps/ai/litellm/app/secret-bridge-key-infra.sops.yaml
  B=kubernetes/apps/ai/model-bridge/app/secret-key-infra.sops.yaml
  K=${SOPS_AGE_KEY_FILE:-$HOME/.config/sops/age/keys.txt}
  T=$(mktemp -d)
  trap 'rm -rf "$T"' EXIT
  SOPS_AGE_KEY_FILE=$K TNWKS_SOPS_AWS_PROFILE=none bin/sops decrypt "$A" > /dev/null
  echo "step 1 ok: the age key alone opens the file"
  env -u SOPS_AGE_KEY -u SOPS_AGE_KEY_FILE -u SOPS_AGE_KEY_CMD XDG_CONFIG_HOME="$T" \
    bin/sops decrypt "$A" > /dev/null
  echo "step 2 ok: the AWS key alone opens the file"
  V=$(openssl rand -hex 32)
  [[ $V =~ ^[0-9a-f]{64}$ ]]
  seal() {
    printf 'apiVersion: v1\nkind: Secret\nmetadata:\n  name: %s\n  namespace: ai\ntype: Opaque\nstringData:\n  BRIDGE_KEY_INFRA: "%s"\n' "$2" "$V" |
      bin/sops encrypt --filename-override "$1" --input-type yaml --output-type yaml > "$T/$2.yaml"
    grep -q '^ *BRIDGE_KEY_INFRA: ENC\[' "$T/$2.yaml"
    [[ $(bin/sops decrypt --extract '["stringData"]["BRIDGE_KEY_INFRA"]' "$T/$2.yaml") == "$V" ]]
  }
  seal "$A" litellm-bridge-key-infra
  seal "$B" model-bridge-key-infra
  mv "$T/litellm-bridge-key-infra.yaml" "$A"
  mv "$T/model-bridge-key-infra.yaml" "$B"
  echo "step 3 ok: 2 files, one new value, both encrypted"
)
```

### Results

| Date | Step | Result |
| --- | --- | --- |
| 2026-12-28 | The age key alone | ok |
| 2026-12-28 | The AWS key alone | ok |
| 2026-12-28 | A new value in both copies | ok |
| 2026-12-28 | LiteLLM and the model bridge on the new key | ok |

The first rotation through the seal, of `bridge-key-infra`, passed on the same day.
