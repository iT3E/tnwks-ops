# Shared Terraform modules

Child modules consumed by the thin root modules under
`infrastructure/terraform/environments/`. Directories are namespaced by
**provider**, and inside each one there is **one file per piece of
infrastructure** (`cognito.tf`, `ses.tf`, `iam_policies.tf`, `iam_roles.tf`, ...).

```
modules/
├── aws/                 # prod account infra: cognito, ses, iam, acm
│   ├── oidc/            # IAM OIDC provider + role that TFC workspaces assume
│   ├── identity/        # organizations, identity center, kms for sops
│   ├── security/        # organization trail, its bucket, read-only audit roles
│   ├── photo-archive/   # write-once photo archive: locked bucket, inventory, four roles
│   └── source-copies/   # copies of outside sources: locked bucket, its policy and lifecycle
├── aws-state/           # state bucket of each root, its policy, CI roles, trail
├── tfc/                 # Terraform Cloud project, workspaces, variable set
├── cloudflare/          # one zone + its settings, WAF ruleset and DNS records
├── github/              # the GitHub account's repositories, rulesets, environments
└── healthchecks/        # healthchecks.io checks notifying one integration
```

| Module | Called by | Provisions |
| --- | --- | --- |
| `aws/` | `environments/prod/aws` | Cognito user pool, groups, seeded users, app clients, custom hosted-UI domain, SES domain identity + DKIM, SMTP IAM user, ACM cert for the auth domain |
| `aws/security/` | `environments/prod/aws` | The AWS parts of the security platform, across the management and the prod account: the organization trail, its bucket, and the read-only roles of its two readers (its README) |
| `aws/photo-archive/` | `environments/prod/aws` | The write-once photo archive: a bucket with Object Lock (a default retention of 365 days since M3), its inventory bucket, and the Roles Anywhere roles of its upload, extension, audit and restore (its README) |
| `aws/source-copies/` | `environments/prod/source-copies` | The bucket for copies of outside sources: Object Lock with a default retention, its policy and its lifecycle. CI plans it and only the owner applies it (its README) |
| `aws/oidc/` | `environments/bootstrap/aws-init` | IAM OIDC provider trusting Terraform Cloud and the role its workspaces assume |
| `tfc/` | `environments/bootstrap/aws-init` | Terraform Cloud project, the workspaces the other environments run in, and the project variable set carrying AWS credentials |
| `aws/identity/` | `environments/bootstrap/aws-identity` | AWS Organizations prod account, Identity Center users/groups/permission sets, KMS key backing SOPS |
| `aws-state/` | `environments/bootstrap/state` | The S3 bucket for the state of each root, its policy, a plan and an apply role with GitHub OIDC for each CI root, and a trail of the object reads and writes of the bucket. Outside `aws/`, so a change of it does not plan prod/aws |
| `cloudflare/` | `environments/prod/cloudflare` | One Cloudflare zone plus zone settings, custom WAF ruleset and DNS records. Instantiated once per domain |
| `github/` | `environments/prod/github` | GitHub repositories from one map, each with optional rulesets, deployment environments and branch policies, Actions permissions and variables, and Dependabot alerts |
| `healthchecks/` | `environments/prod/healthchecks` | healthchecks.io heartbeat checks, all notifying one existing integration (looked up by kind) |

## Conventions

- **One file per piece of infrastructure.** Split by resource type or concern
  (`iam_policies.tf` separate from `iam_roles.tf`), not one file per provider.
- `versions.tf` declares `required_providers` **without** version constraints.
  Pinning belongs to the calling environment so every caller resolves one
  consistent provider version.
- No `backend.tf` and no `provider` blocks. Child modules inherit both from the
  caller. Where a module needs an aliased provider it declares
  `configuration_aliases` and the environment passes it explicitly.
- **No secret loading inside a module.** `data "sops_file"` uses a path relative
  to the root module, so decryption happens in the environment and values are
  passed in as variables. Keeps modules independent of where secrets sit on disk.
