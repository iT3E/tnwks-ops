# bootstrap/aws-identity

The AWS organization, Identity Center and the SOPS KMS key, in the management
account. modules/aws/identity holds the resources, this root the values. The
owner plans it by hand with the SSO admin login of the management account. It
is not a CI root, so a merge starts no Terraform job for it.

Effort 0018 in tnwks-coe (Leave HCP Terraform and rebuild the Terraform state),
workstream WS3, issue https://github.com/iT3E/tnwks-ops/issues/3068.

## State

The state bucket of bootstrap/state, key
bootstrap/aws-identity/terraform.tfstate, with the native lock file
(backend.tf). The state comes from the workspace of this root in HCP
Terraform: a checked version, pushed to the key (Design Doc 4.1.6).

## The prod account email

The email of the prod account comes from secrets.sops.yaml in this directory,
under the key aws_account_prod_email (step O1 of the Execution Plan). The file
follows the infrastructure/terraform rule of .sops.yaml. The root has no
default for it, so a missing key stops the plan.

## Guards

- The prod account: prevent_destroy, and ignore_changes on role_name, which
  the Organizations API does not return. With close_on_deletion, its destroy
  closes it.
- The SOPS KMS key and its alias: a plain key and alias with prevent_destroy,
  in place of the registry module. moved.tf moves them from the module
  addresses.
- Identity Center: the SSO user and group, the group membership, the admin
  permission set and its 2 account assignments, each with prevent_destroy.

## The plan gate

plan-gate.toml sets the move mode: the gate fails each change and each import.
A plan may hold only no-ops, reads and moves with no action.

## The move, by hand

With the SSO admin profile of the management account in AWS_PROFILE, from
this directory, on a checkout of the move pull request:

    terraform init
    terraform state push <the trusted version>
    terraform plan -out=tfplan
    terraform show -json tfplan > plan.json
    python3 ../../../../../.github/scripts/terraform-plan-gate.py \
      --plan plan.json --residuals plan-gate.toml --summary gate.md

The plan must show no changes, so the move needs no apply. tfplan, plan.json
and the downloaded version hold the values of the state: delete them and
gate.md after the run.

## The refactor change, by hand

After the move, on a checkout of the refactor change, with the same login:

    terraform init
    terraform plan -out=tfplan
    terraform show -json tfplan > plan.json
    python3 ../../../../../.github/scripts/terraform-plan-gate.py \
      --plan plan.json --residuals plan-gate.toml --summary gate.md
    terraform apply tfplan
    terraform plan

The first plan must show the 2 moves of moved.tf with no action, and no other
change. The last plan must show no changes. Delete tfplan, plan.json and
gate.md after the run.
