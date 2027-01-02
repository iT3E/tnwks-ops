# bootstrap/state

The state root of the Terraform roots of this repository: workstream WS1 of
effort 0018 (Leave HCP Terraform and rebuild the Terraform state) in
tnwks-coe, issue https://github.com/iT3E/tnwks-ops/issues/3066.
modules/aws-state holds the resources, this root the values. CI applies it:
step 0 with the temporary role of aws-identity, and each later change with
its own apply role in the environment state-admin (Design Doc 4.1.13).

## What it makes

- The permissions boundary of the CI roles, first, before any role.
- The state bucket, in the management account: versions on, an old version
  expires 90 days after a newer one, Block Public Access on all 4 settings,
  bucket owner enforced, SSE-S3, and prevent_destroy.
- The bucket policy. It denies plain HTTP. It denies each principal but the
  17 CI roles and the SSO admin role. Only the SSO admin role may delete the
  bucket, its policy or an old version. The apply role of bootstrap/state
  may change only the policy, versions, encryption, lifecycle, public access
  block, ownership controls and tags (Q14 a); each other change of the
  bucket stays with the SSO admin role. The
  keys of each root are open only to the roles of that root and the SSO admin
  role.
- 17 CI roles: 2 for each of the 8 roots that CI plans and applies, and a plan
  role for prod/source-copies, which only the owner applies. Each trusts the
  GitHub OIDC
  provider of the account with the audience, the repository ID and the
  subject, and each carries the permissions boundary.
- A trail of the object reads and writes of the bucket (data events only),
  with its own log bucket. Log files are deleted after 90 days.

## Contracts for the other roots

C1, the backend block of each root:

    terraform {
      backend "s3" {
        bucket       = "tnwks-ops-terraform-state"
        key          = "<root path under environments/>/terraform.tfstate"
        region       = "us-west-2"
        use_lockfile = true
      }
    }

The block holds no login and no workspace key. The lock file is the key with
the suffix .tflock.

C2, the roles: tnwks-tf-<root path with - for />-<plan|apply>.

| Root | Plan role | Apply role | Key |
| --- | --- | --- | --- |
| prod/aws | tnwks-tf-prod-aws-plan | tnwks-tf-prod-aws-apply | prod/aws/terraform.tfstate |
| prod/cloudflare | tnwks-tf-prod-cloudflare-plan | tnwks-tf-prod-cloudflare-apply | prod/cloudflare/terraform.tfstate |
| prod/github | tnwks-tf-prod-github-plan | tnwks-tf-prod-github-apply | prod/github/terraform.tfstate |
| prod/healthchecks | tnwks-tf-prod-healthchecks-plan | tnwks-tf-prod-healthchecks-apply | prod/healthchecks/terraform.tfstate |
| prod/mikrotik | tnwks-tf-prod-mikrotik-plan | tnwks-tf-prod-mikrotik-apply | prod/mikrotik/terraform.tfstate |
| prod/unifi | tnwks-tf-prod-unifi-plan | tnwks-tf-prod-unifi-apply | prod/unifi/terraform.tfstate |
| prod/source-copies | tnwks-tf-prod-source-copies-plan | None: the owner applies it (`owner_applied`) | prod/source-copies/terraform.tfstate |
| bootstrap/aws-identity | tnwks-tf-bootstrap-aws-identity-plan | tnwks-tf-bootstrap-aws-identity-apply | bootstrap/aws-identity/terraform.tfstate |
| bootstrap/state | tnwks-tf-bootstrap-state-plan | tnwks-tf-bootstrap-state-apply | bootstrap/state/terraform.tfstate |

A root with `owner_applied = true` in main.tf gets a plan role and no apply
role. No CI role can write its key, so no CI job can apply it: the owner applies
it from his desktop with the SSO admin login. Its entry in
.github/ci/domains.toml has the same field, and a test keeps the two the same.
Each other root has both roles.

The subjects in each trust, for the repository iT3E/tnwks-ops:

| Role | Subjects | Job |
| --- | --- | --- |
| Plan of a root but the 2 bootstrap roots | repo:iT3E/tnwks-ops:pull_request, repo:iT3E/tnwks-ops:ref:refs/heads/main and repo:iT3E/tnwks-ops:environment:state-move | The plan job of a pull request and the drift run on main, which set no GitHub environment, and the check job of state-move.yaml, which runs in the environment state-move (main only) |
| Plan of bootstrap/aws-identity and bootstrap/state | repo:iT3E/tnwks-ops:ref:refs/heads/main and repo:iT3E/tnwks-ops:environment:state-move | The check job of state-move.yaml, in the environment state-move, which deploys from main only. Never a pull request |
| Apply of a prod root | repo:iT3E/tnwks-ops:environment:prod | The apply job, which runs in the prod environment. That environment admits only protected branches |
| Apply of bootstrap/aws-identity | repo:iT3E/tnwks-ops:environment:state-admin | The write job of state-move.yaml in state-admin |
| Apply of bootstrap/state | repo:iT3E/tnwks-ops:environment:prod and environment:state-admin | prod only for step 0. The change of step 4 of the first evening removes it |

Rights:

| Role | In the bucket | Outside the bucket |
| --- | --- | --- |
| Plan | List the prefix of the root. Read its key. Write and delete its lock file | prod/aws: assume tnwks-org-init-role in an account of the organization, and read the objects of the management account that prod/aws manages. prod/source-copies: assume tnwks-org-init-role. aws-identity: read the organization, Identity Center, KMS and IAM. bootstrap/state: read the 2 buckets, the CI roles, the boundary and the trail, and simulate the CI roles. Other roots: none |
| Apply | As the plan role, and write its key | prod/aws: as the plan role, and change those objects. aws-identity: change Identity Center, the SOPS key, the SOPS role and policies, and the prod account, and make and delete the seal role. bootstrap/state: change the settings of the 2 buckets (no delete), the CI roles, the boundary (no delete) and the trail. Other roots: none |

The 2 apply roles of the bootstrap roots also hold the denies of the boundary
in their own policy, and may not change their own policies or boundary. The
apply role of aws-identity may not change its own trust either. The apply
role of bootstrap/state may, because the change of step 4 removes prod from
it. A
change of the policy of the apply role of bootstrap/state is a break-glass
step with the SSO admin login.

## The permissions boundary

tnwks-tf-boundary (iam_boundary.tf of modules/aws-state). Each CI role
carries it, and each role or user that a CI role makes must carry it.

| Statement | Effect |
| --- | --- |
| Allow each action | The policy of each role still sets its rights |
| Deny iam:CreateRole, iam:CreateUser, iam:PutRolePermissionsBoundary and iam:PutUserPermissionsBoundary, unless the request sets this boundary | No role or user is made outside the boundary |
| Deny iam:DeleteRolePermissionsBoundary and iam:DeleteUserPermissionsBoundary | No role or user leaves the boundary |
| Deny iam:DeletePolicy on the boundary | No CI role deletes it, the apply role of bootstrap/state too |
| Deny each other change of the boundary, and s3:PutBucketPolicy and s3:DeleteBucketPolicy on the state bucket, to each principal but the apply role of bootstrap/state | Only that role changes them. The bucket policy leaves the delete of itself to the SSO admin role |
| Deny kms:ScheduleKeyDeletion and kms:DisableKey | No CI role deletes or turns off a KMS key |
| Deny organizations:CloseAccount, organizations:RemoveAccountFromOrganization and organizations:LeaveOrganization | No CI role closes the prod account or takes it out of the organization |
| Deny each change of the policies and of the boundary of a CI role, to each principal but the apply role of bootstrap/state | No CI role widens its own rights |

Outside the boundary: the SSO admin role, the HCP run role (aws-init), the
temporary role of step 0 (its own policy holds the same denies, but the one
on the boundary, which it makes), the SOPS role of aws-identity, and the roles
in the prod account, because a boundary works only in its own account.

## Step 0, by CI

The step 0 entry of .github/ci/state-move.toml runs it, after the owner label
and the approval in the environment external-contributions (Design Doc
4.1.13). The write job runs these steps from the root, with Terraform 1.11 or
later. Each command stops the job on a fault:

    # 1. The temporary role of aws-identity (tnwks-step0-bootstrap-state).
    #    Apply on local state, with the bucket policy held back. The gate
    #    passes only creates, and no create of the bucket policy.
    printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
    terraform init -lockfile=readonly -input=false
    terraform plan -var bucket_policy_enabled=false -out="$RUNNER_TEMP/step0.tfplan"
    terraform apply "$RUNNER_TEMP/step0.tfplan"

    # 2. Same role. Copy the state into its key and read it back. A fault
    #    exits non-zero, and the bucket policy stays off.
    rm backend_override.tf
    ../../../../../bin/terraform-state-copy .

    # 3. Assume tnwks-tf-bootstrap-state-apply, with retries for up to 2
    #    minutes while IAM makes the new role usable. Plan from the key with
    #    the policy on. The gate passes only the create of
    #    module.state.aws_s3_bucket_policy.state[0]. Apply.
    terraform plan -out="$RUNNER_TEMP/step0-policy.tfplan"
    terraform apply "$RUNNER_TEMP/step0-policy.tfplan"

    # 4. Same role. Simulate each CI role against its policies and the
    #    boundary. An allow of a create without the boundary, or of a delete
    #    of the boundary or of a KMS key, exits non-zero. The Identity Center
    #    result goes in the job summary.
    ../../../../../bin/terraform-boundary-check .

    # Always: delete the state files, the binary plans and the plan JSON.
    rm -f terraform.tfstate terraform.tfstate.backup "$RUNNER_TEMP"/step0*.tfplan

bin/terraform-state-copy runs init with the migrate option, pulls the key and
compares it with the local state (bin/terraform-state-compare). It prints
names and equal or differ, never a value. .gitignore keeps override files and
local state files out of git.

Checks after step 0:

- The boundary exists, and each CI role carries it.
- The bucket has versions on, the rule expire-old-versions, Block Public
  Access on all 4 settings, and the policy of this root.
- The key bootstrap/state/terraform.tfstate exists, and the local state file
  is gone.
- A create of a role without the boundary fails with each CI role: step 4,
  bin/terraform-boundary-check, with tests in
  .github/scripts/test_terraform_state_compare.py.
- A read of a key with a role that the policy does not name fails (threat 1
  in section 7 of the Design Doc). A test read appears in the trail.

The change after step 0, on the same evening, sets step0_role to null in
aws-identity, which deletes the temporary role.

## The way back

The state is in its key before the policy goes on:

- A fault before the copy: no policy is on, and the temporary role still
  reaches the bucket. A rerun of the write job applies this root again on
  local state, with import blocks for the objects that exist.
- A fault after the copy: the state is in the key, and the apply role of
  bootstrap/state can write it. A rerun plans from the key and puts the
  policy on.
- After the time limit of the temporary role: the SSO admin role, as break
  glass.
- A fault in the bucket policy locks each principal out: the root user of the
  management account deletes the bucket policy (the root user can always do
  that), and the SSO admin login applies this root again. Break glass.
- The bucket is lost: apply this root again on local state with the SSO admin
  login, with import blocks for the boundary, the 17 roles and the trail,
  which still exist (section 6 of the Design Doc). Break glass.
- Revert the code: this root can apply a removal of each object but the
  bucket, the bucket policy and the boundary, whose deletes stay with the SSO
  admin role; prevent_destroy keeps the bucket.
