# The bucket for copies of outside sources

A locked bucket in the prod account that holds copies of the outside sources
that the clusters use (effort 0023, issue #3397). The Terraform root is
`infrastructure/terraform/environments/prod/source-copies`. CI plans it, and
only the owner applies it, from his desktop. The
[README of the module](../../infrastructure/terraform/modules/aws/source-copies/README.md)
has the settings and who may do what.

## Before the first apply

1. The change that adds the plan role is applied: the State move run of
   bootstrap/state on main passed.
2. The registry test of the effort passed (task 4.1), and the off-site key kit
   has the MFA recovery of both root users (task 2.3).
3. The monthly budget has room. At its limit, the budget action refuses a new
   bucket.
4. The desktop has Terraform 1.17.1, the version of CI, and the AWS CLI v2.

Until the first apply, each CI plan of this root shows 8 to add. This is
expected, so apply soon after the merge.

## 1. Log in

Two logins, each with the permission set AdministratorAccess: `sso` in the
management account, for the state, and `sso-prod` in the prod account, for the
bucket. Once, make the second one and choose the prod account:

```bash
aws configure sso --profile sso-prod
```

Each time, from an up-to-date main:

```bash
unset AWS_PROFILE AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
aws sso login --profile sso
aws sso login --profile sso-prod
aws organizations list-accounts --profile sso --query 'Accounts[].[Name,Id]' --output table

export TF_VAR_prod_account_id=<the ID of the prod account, from the table>
export TF_VAR_prod_profile=sso-prod
W="$(mktemp -d)"
cd infrastructure/terraform/environments/prod/source-copies
```

Take the ID from the table, not from the login: Terraform then stops if
`sso-prod` is a login in another account.

## 2. Init

```bash
terraform init -lockfile=readonly -backend-config=profile=sso
```

## 3. Plan and apply with a lock of 1 day

```bash
terraform plan -var default_retention_days=1 -out="$W/day1.tfplan"
```

Go on only if the plan shows all of this:

- `Plan: 8 to add, 0 to change, 0 to destroy`;
- `default_retention_days = 1`;
- `admin_role_stays_allowed = true`. The plan itself stops if the policy would
  lock out the login of this run;
- `admin_role_arn` is the role of the login. This command shows the same role
  name, with the same suffix:
  `aws sts get-caller-identity --profile sso-prod --query Arn --output text`.

The plan stops with an error if the policy would lock out the SSO admin role or
the login of the run.

```bash
terraform apply "$W/day1.tfplan"
```

## 4. Check

```bash
B="$(terraform output -raw bucket_name)"

# The settings: COMPLIANCE and 1 day, then 92 days, 1 day, the markers and 7 days.
aws s3api get-object-lock-configuration --profile sso-prod --bucket "$B"
aws s3api get-bucket-lifecycle-configuration --profile sso-prod --bucket "$B"

# The SSO admin role can still write the policy: the same policy again, no error.
aws s3api get-bucket-policy --profile sso-prod --bucket "$B" --query Policy --output text > "$W/policy.json"
aws s3api put-bucket-policy --profile sso-prod --bucket "$B" --policy "file://$W/policy.json"

# A test version gets the lock. The date is one day from now.
echo test > "$W/test"
V="$(aws s3api put-object --profile sso-prod --bucket "$B" --key test/lock --body "$W/test" --query VersionId --output text)"
aws s3api head-object --profile sso-prod --bucket "$B" --key test/lock --version-id "$V" --query '[ObjectLockMode,ObjectLockRetainUntilDate]'

# This must fail with AccessDenied: nobody deletes a locked version.
aws s3api delete-object --profile sso-prod --bucket "$B" --key test/lock --version-id "$V"
```

Then the role that CI uses in the prod account. The first command passes. Each of
the other three must fail with AccessDenied:

```bash
aws configure set role_arn "arn:aws:iam::$TF_VAR_prod_account_id:role/tnwks-org-init-role" --profile source-copies-check
aws configure set source_profile sso --profile source-copies-check
aws configure set region us-west-2 --profile source-copies-check

aws s3api get-object-lock-configuration --profile source-copies-check --bucket "$B"
aws s3api put-bucket-policy --profile source-copies-check --bucket "$B" --policy "file://$W/policy.json"
aws s3api get-object --profile source-copies-check --bucket "$B" --key test/lock "$W/read"

# No version ID: the lock does not stop this one, so only the policy can refuse it.
aws s3api delete-object --profile source-copies-check --bucket "$B" --key test/lock
```

If a check fails, stop here and take [the way back](#the-way-back): the lock is
1 day.

## 5. Plan and apply with a lock of 91 days

```bash
terraform plan -out="$W/day91.tfplan"
```

It must show `0 to add, 1 to change, 0 to destroy`: the default retention of
`module.source_copies.aws_s3_bucket_object_lock_configuration.copies` goes from 1
to 91, in place. Then:

```bash
terraform apply "$W/day91.tfplan"
aws s3api get-object-lock-configuration --profile sso-prod --bucket "$B"
terraform plan   # No changes
rm -r "$W"
```

The test version keeps its lock of 1 day. The lifecycle removes it, or delete it
by its version ID the next day. Then a pull request deletes the `plan-gate.toml`
of this root and adds `prevent_destroy = true` to the bucket, and the CI plan
shows no changes.

## Change the lock later

Change the default of `default_retention_days` in a pull request, merge it, and
do steps 1, 2 and 5. It is an update of the same bucket. New versions get the new
lock, and a version that exists keeps its own. A lock of more than 91 days also
needs a higher `lock_cap_days` and `expiration_days` in `main.tf`.

## The way back

| When | What to do |
| --- | --- |
| The apply stopped in the middle | Plan and apply again. The policy goes on last |
| The bucket is empty | `terraform destroy -var default_retention_days=1`, with the same logins |
| The bucket holds test versions only | Wait until the lock of 1 day ends. Delete each version and each delete marker by its version ID, then destroy |
| The bucket holds versions with a lock of 91 days | The bucket stays until the last lock ends. Nobody can shorten a lock in compliance mode. For a shorter lock of new versions, apply a lower `default_retention_days` |
| The bucket has `prevent_destroy` (after step 5) | A destroy first needs a pull request that removes it. Merge that, then take the row above that fits |
| A change of the policy or the lifecycle is wrong | Revert it in Git, merge, and apply again |
| The policy locks the SSO admin role out | Log in as the root user of the prod account, delete the bucket policy, correct the code, and apply again |

`aws s3api list-object-versions --profile sso-prod --bucket "$B"` lists the
versions and the delete markers. Run a destroy only when this list is empty. A
destroy of a bucket that is not empty fails at the bucket, but it has then already
removed the policy, the lifecycle and the default lock. If that happens, plan and
apply again at once.
