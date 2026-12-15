## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## The import blocks of the rebuild of the state (effort 0018, Design Doc 4.1.6): the 14 objects of
## this root. Each ID comes from a data source of the management account, so no ID is written
## here. The owner runs the plan, the gate and the apply by hand (README.md).
## ---------------------------------------------------------------------------------------------------------------------

data "aws_caller_identity" "current" {}

data "aws_organizations_organization" "current" {}

data "aws_ssoadmin_instances" "current" {}

data "aws_identitystore_user" "it_admin" {
  identity_store_id = local.import_identity_store_id

  alternate_identifier {
    unique_attribute {
      attribute_path  = "UserName"
      attribute_value = "it-admin"
    }
  }
}

data "aws_identitystore_group" "admin" {
  identity_store_id = local.import_identity_store_id

  alternate_identifier {
    unique_attribute {
      attribute_path  = "DisplayName"
      attribute_value = "admin_group"
    }
  }
}

data "aws_identitystore_group_memberships" "admin" {
  identity_store_id = local.import_identity_store_id
  group_id          = data.aws_identitystore_group.admin.group_id
}

data "aws_ssoadmin_permission_set" "admin" {
  instance_arn = local.import_instance_arn
  name         = "AdministratorAccess"
}

data "aws_iam_policy" "kms_sops" {
  name = "iam-policy-kms-sops"
}

data "aws_kms_alias" "sops" {
  name = "alias/kms-sops"
}

locals {
  import_identity_store_id = tolist(data.aws_ssoadmin_instances.current.identity_store_ids)[0]
  import_instance_arn      = tolist(data.aws_ssoadmin_instances.current.arns)[0]
  import_permission_set    = "${data.aws_ssoadmin_permission_set.admin.arn},${local.import_instance_arn}"
  import_admin_group       = data.aws_identitystore_group.admin.group_id

  # The prod member account, by its name in the code.
  import_prod_account_id = one([
    for account in data.aws_organizations_organization.current.accounts : account.id
    if account.name == "tnwks-ops-aws-prod"
  ])

  # The membership of the SSO user in the admin group.
  import_membership_id = one([
    for membership in data.aws_identitystore_group_memberships.admin.group_memberships : membership.membership_id
    if try(membership.member_id.user_id, membership.member_id[0].user_id) == data.aws_identitystore_user.it_admin.user_id
  ])
}

import {
  to = module.identity.aws_organizations_account.prod_aws_account
  id = local.import_prod_account_id
}

import {
  to = module.identity.aws_identitystore_user.sso_user_it_admin
  id = "${local.import_identity_store_id}/${data.aws_identitystore_user.it_admin.user_id}"
}

import {
  to = module.identity.aws_identitystore_group.sso_group_admin
  id = "${local.import_identity_store_id}/${local.import_admin_group}"
}

import {
  to = module.identity.aws_identitystore_group_membership.sso_group_membership
  id = "${local.import_identity_store_id}/${local.import_membership_id}"
}

import {
  to = module.identity.aws_ssoadmin_permission_set.sso_admin_permission_set
  id = local.import_permission_set
}

import {
  to = module.identity.aws_ssoadmin_permission_set_inline_policy.this
  id = local.import_permission_set
}

import {
  to = module.identity.aws_ssoadmin_account_assignment.sso_account_assignment_orgowner
  id = "${local.import_admin_group},GROUP,${data.aws_caller_identity.current.account_id},AWS_ACCOUNT,${local.import_permission_set}"
}

import {
  to = module.identity.aws_ssoadmin_account_assignment.sso_account_assignment_prod
  id = "${local.import_admin_group},GROUP,${local.import_prod_account_id},AWS_ACCOUNT,${local.import_permission_set}"
}

import {
  to = module.identity.aws_iam_user_policy.tnwks_init_user_policy
  id = "tnwks-init-user:disable-all-access"
}

import {
  to = module.identity.module.iam_policy_kms_sops.aws_iam_policy.policy[0]
  id = data.aws_iam_policy.kms_sops.arn
}

import {
  to = module.identity.module.iam_assumable_role_sops.aws_iam_role.this[0]
  id = "iam-role-sops"
}

import {
  to = module.identity.module.iam_assumable_role_sops.aws_iam_role_policy_attachment.this["kms_sops"]
  id = "iam-role-sops/${data.aws_iam_policy.kms_sops.arn}"
}

import {
  to = module.identity.aws_kms_key.sops
  id = data.aws_kms_alias.sops.target_key_id
}

import {
  to = module.identity.aws_kms_alias.sops
  id = "alias/kms-sops"
}
