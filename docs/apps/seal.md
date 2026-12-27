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
