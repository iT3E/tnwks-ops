# bootstrap/aws-identity

The AWS organization, Identity Center and the SOPS KMS key, in the management
account. modules/aws/identity holds the resources, this root the values. The
owner plans and applies it by hand with the SSO admin login of the management
account. It is not a CI root, so a merge starts no Terraform job for it.

Effort 0018 in tnwks-coe (Leave HCP Terraform and rebuild the Terraform state),
workstream WS3, issue https://github.com/iT3E/tnwks-ops/issues/3068.

## State

The state bucket of bootstrap/state, key
bootstrap/aws-identity/terraform.tfstate, with the native lock file
(backend.tf).

## The prod account email

The email of the prod account comes from secrets.sops.yaml in this directory,
under the key aws_account_prod_email (step O1 of the Execution Plan). The file
follows the infrastructure/terraform rule of .sops.yaml. The root has no
default for it, so a missing key stops the plan.

## Guards

These stop a replace or a destroy before the first plan (Design Doc 4.1.7):

- The prod account: prevent_destroy, and ignore_changes on role_name, which
  the Organizations API does not return.
- The SOPS KMS key and its alias: a plain key and alias with prevent_destroy,
  in place of the registry module.
- Identity Center: the SSO user and group, the group membership, the admin
  permission set and its 2 account assignments, each with prevent_destroy.

## A run by hand

With the SSO admin profile of the management account in AWS_PROFILE, from
this directory:

    terraform init
    terraform plan -out=tfplan
    terraform show -json tfplan > plan.json
    python3 ../../../../../.github/scripts/terraform-plan-gate.py \
      --plan plan.json --residuals plan-gate.toml --summary gate.md
    terraform apply tfplan
    terraform plan

The gate passes when each change is an import with no action, or matches an
entry of plan-gate.toml by address and action (contract C3). Apply only when
it passes. The last plan must show no changes. plan.json holds the values of
the SOPS file, so delete it, gate.md and tfplan after the run.
