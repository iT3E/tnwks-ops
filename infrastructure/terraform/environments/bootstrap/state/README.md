# bootstrap/state

The state root of the Terraform roots of this repository: workstream WS1 of
effort 0018 (Leave HCP Terraform and rebuild the Terraform state) in
tnwks-coe, issue https://github.com/iT3E/tnwks-ops/issues/3066.
modules/aws-state holds the resources, this root the values. The owner
applies it by hand with the SSO admin login of the management account. It is
not a CI root.

## What it makes

- The state bucket, in the management account: versions on, an old version
  expires 90 days after a newer one, Block Public Access on all 4 settings,
  bucket owner enforced, SSE-S3, and prevent_destroy.
- The bucket policy. It denies plain HTTP. It denies each principal but the
  12 CI roles and the SSO admin role. Only the SSO admin role may delete the
  bucket or an old version, or change the policy, versions, public access,
  encryption or lifecycle. The keys of each root are open only to the roles
  of that root and the SSO admin role.
- 12 CI roles, 2 for each CI root. Each trusts the GitHub OIDC provider of the
  account with the audience, the repository ID and the subject.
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
| bootstrap/aws-identity | none: the SSO admin role only | none | bootstrap/aws-identity/terraform.tfstate |
| bootstrap/state | none: the SSO admin role only | none | bootstrap/state/terraform.tfstate |

The subjects in each trust, for the repository iT3E/tnwks-ops:

| Role | Subjects | Job |
| --- | --- | --- |
| Plan | repo:iT3E/tnwks-ops:pull_request and repo:iT3E/tnwks-ops:ref:refs/heads/main | The plan job of a pull request, and the drift run on main. Neither job may set a GitHub environment |
| Apply | repo:iT3E/tnwks-ops:environment:prod | The apply job, which runs in the prod environment. That environment admits only protected branches |

Rights:

| Role | In the bucket | Outside the bucket |
| --- | --- | --- |
| Plan | List the prefix of the root. Read its key. Write and delete its lock file | prod/aws: assume tnwks-org-init-role in an account of the organization, and read the objects of the management account that prod/aws manages. Other roots: none |
| Apply | As the plan role, and write its key | prod/aws: as the plan role, and change those objects. Other roots: none |

## The first apply and the move into the bucket

Step O2 of the execution plan (steps 0.3 and 0.4 of the Design Doc). With
Terraform 1.11 or later and the SSO admin login of the management account:

    cd infrastructure/terraform/environments/bootstrap/state
    export AWS_PROFILE=<the SSO admin profile of the management account>

    # 1. Apply on local state. The override file replaces the s3 backend.
    printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
    terraform init -lockfile=readonly
    terraform plan -out="$HOME/bootstrap-state.tfplan"   # only creates
    terraform apply "$HOME/bootstrap-state.tfplan"

    # 2. Move the state into its key. Answer yes to the copy.
    rm backend_override.tf
    terraform init -migrate-state -lockfile=readonly
    terraform plan                                       # no changes
    rm terraform.tfstate terraform.tfstate.backup "$HOME/bootstrap-state.tfplan"

.gitignore keeps override files and local state files out of git.

Checks after the move:

- The bucket has versions on, the rule expire-old-versions, Block Public
  Access on all 4 settings, and the policy of this root.
- The key bootstrap/state/terraform.tfstate exists, and the local state file
  is gone.
- The 12 roles exist.
- A read of a key with a role that the policy does not name fails (threat 1
  in section 7 of the Design Doc). A test read appears in the trail.

## The way back

- To local state: write backend_override.tf as in step 1, and run terraform
  init -migrate-state. The state is then local again.
- A fault in the bucket policy locks each principal out: the root user of the
  management account deletes the bucket policy (the root user can always do
  that), and the SSO admin login applies this root again.
- The bucket is lost: apply this root again on local state, with import
  blocks for the 12 roles and the trail, which still exist (section 6 of the
  Design Doc).
- Revert the code: this root can apply a removal of each object but the
  bucket; prevent_destroy keeps the bucket.
