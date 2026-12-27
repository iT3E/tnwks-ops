# SOPS

Every secret in the repo is a `*.sops.yaml` file. `.sops.yaml` sets the
recipients per path; first match wins:

| Recipient | Decrypts | Used by |
| --- | --- | --- |
| the legacy age key and the homelab-ms-01 age key (`.sops.yaml`'s header) | every file | you |
| the Flux class key and apps key of each WSL site | the files of `kubernetes/`, by side ([`flux-lockdown.md`](flux-lockdown.md)) | Flux (Secrets `sops-age-class` and `sops-age-apps`) |
| AWS KMS `kms-sops` via `iam-role-sops` | every file | you, through IAM Roles Anywhere |
| CI age key | `environments/prod/mikrotik/` and `infrastructure/edgeos/` only | the self-hosted runner ([`../network/ci.md`](../network/ci.md)) |

The role `iam-role-sops-seal` can encrypt with the same KMS key and can decrypt no
file (effort 0012).

For Kubernetes manifests only `data` and `stringData` are encrypted, so key
names stay readable.

## Day to day

Decryption uses your age key (`SOPS_AGE_KEY_FILE`, set by `.envrc`), so it
needs no AWS access:

```bash
sops path/to/secrets.sops.yaml                       # edit in $EDITOR
sops -d --extract '["key"]' path/to/secrets.sops.yaml
sops --set '["key"] "value"' path/to/secrets.sops.yaml
```

Encrypting a new file, `sops updatekeys` and a new data key
(`sops --rotate --in-place <file>`) also need the KMS recipient. The flag
form works with the pinned sops and with older ones that have no `rotate`
subcommand. Inside the repo `bin/sops` (on PATH via `.envrc`) runs sops
with the `tnwks-sops` AWS profile for that process only; set it up once with
`task aws:ra-cert` and `task aws:ra-profile`
([`../../infrastructure/terraform/environments/prod/aws/rolesanywhere/README.md`](../../infrastructure/terraform/environments/prod/aws/rolesanywhere/README.md)).

New files: name them `*.sops.yaml` under a path `.sops.yaml` covers, then
`sops -e -i <file>`.

## A new value

Before you write a new value into an encrypted file, give the file a new
data key:

```bash
bin/sops --rotate --in-place path/to/secrets.sops.yaml
sops path/to/secrets.sops.yaml                       # then write the value
```

Each file has one data key, and its recipients only wrap that key.
`sops updatekeys`, `sops --set` and `sops <file>` keep it. So without the
rotate, whoever can open an older version of the file (a recipient that has
since left the rule, through the history of git) can open the new value
too. The rotate needs the KMS recipient, so run it with `bin/sops`. Rotate
and write the value in the same commit.

## After changing recipients

Re-key every file so its recipients match `.sops.yaml` again:

```bash
for f in $(git ls-files '*.sops.yaml'); do sops updatekeys -y "$f"; done
```

Never decrypt files in place to bulk-edit them: the plaintext lands in the
working tree, one `git add` away from a commit. Edit with `sops <file>`, which
keeps the decrypted copy in a temporary file.
