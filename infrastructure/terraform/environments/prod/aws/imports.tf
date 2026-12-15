## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## The import blocks of the rebuild of the state (effort 0018, Design Doc 4.1.6): 124 of the 134
## objects of this root. The other 10 are residuals that the first apply creates (plan-gate.toml).
## Each ID comes from a data source, a name in the code, or the list import_ids_to_read below. No
## account number and no SOPS value is written here.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_organizations_organization" "management" {
  provider                 = aws.management
  return_organization_only = true
}

data "aws_caller_identity" "management" {
  provider = aws.management
}

data "aws_acm_certificate" "auth" {
  provider    = aws.us_east_1
  domain      = "auth.tnwks.us"
  most_recent = true
}

data "aws_cognito_user_pools" "auth" {
  name = "tnwks-auth"
}

data "aws_cognito_user_pool_clients" "auth" {
  user_pool_id = local.import_user_pool_id
}

data "aws_iam_policy" "ses_sender" {
  name = "ses_sender"
}

data "aws_iam_access_keys" "smtp_user" {
  user = "smtp_user"
}

data "aws_organizations_policies" "scp" {
  provider = aws.management
  filter   = "SERVICE_CONTROL_POLICY"
}

data "aws_organizations_policy" "scp" {
  provider  = aws.management
  for_each  = toset(data.aws_organizations_policies.scp.ids)
  policy_id = each.value
}

data "aws_iam_openid_connect_provider" "github" {
  provider = aws.management
  url      = "https://token.actions.githubusercontent.com"
}

locals {
  import_prod_account       = data.aws_caller_identity.current.account_id
  import_management_account = data.aws_caller_identity.management.account_id
  import_user_pool_id       = one(data.aws_cognito_user_pools.auth.ids)
  import_user_pool_clients  = zipmap(data.aws_cognito_user_pool_clients.auth.client_names, data.aws_cognito_user_pool_clients.auth.client_ids)

  import_backups_bucket   = "tnwks-homelab-backups-${local.import_prod_account}"
  import_trail_bucket     = "tnwks-cloudtrail-${local.import_prod_account}"
  import_archive_bucket   = "tnwks-photo-archive-${local.import_prod_account}"
  import_inventory_bucket = "tnwks-photo-archive-inventory-${local.import_prod_account}"

  # The user names of the 3 Cognito users and the SES domain are SOPS values, and an import ID
  # cannot be sensitive. The ID attribute of these objects holds the same value already, and the
  # mask step of the job masks the values of the SOPS file of this root.
  import_cognito_usernames = {
    admin  = nonsensitive(data.sops_file.secrets.data["admin_email"])
    viewer = nonsensitive(data.sops_file.secrets.data["viewer_email"])
    kiosk  = nonsensitive(data.sops_file.secrets.data["kiosk_email"])
  }
  import_ses_domain = nonsensitive(data.sops_file.secrets.data["ses_domain"])

  import_restrict_provisioning_policy_id = one([
    for id, policy in data.aws_organizations_policy.scp : id
    if policy.name == "tnwks-budget-restrict-provisioning"
  ])

  # The keys of the maps of main.tf and of the modules, for the import blocks with for_each.
  import_backups_sites       = toset(["wsl-02"])
  import_backups_prefixed    = toset(["agents", "agents-finance", "agents-main", "agents-household", "agents-infra"])
  import_photo_archive_roles = toset(["upload", "extend", "audit", "restore"])
  import_audit_policy_arns = {
    security-audit = "arn:aws:iam::aws:policy/SecurityAudit"
    view-only      = "arn:aws:iam::aws:policy/job-function/ViewOnlyAccess"
  }

  # The IDs that no data source of the locked provider reads: the Roles Anywhere trust anchor and
  # profiles (by name), and the budget action. The owner reads each one, an export of the console
  # or the CLI, before the import plan. Until each is filled in, the plan stops at its import
  # block. They are IDs, not credentials.
  import_ids_to_read = {
    "tnwks-ops-ca"                       = "TO-READ"
    "tnwks-ops-sops"                     = "TO-READ"
    "tnwks-ops-backups"                  = "TO-READ"
    "tnwks-ops-backups-wsl-02"           = "TO-READ"
    "tnwks-ops-backups-agents"           = "TO-READ"
    "tnwks-ops-backups-agents-finance"   = "TO-READ"
    "tnwks-ops-backups-agents-main"      = "TO-READ"
    "tnwks-ops-backups-agents-household" = "TO-READ"
    "tnwks-ops-backups-agents-infra"     = "TO-READ"
    "tnwks-ops-security-audit"           = "TO-READ"
    "tnwks-ops-security-trail"           = "TO-READ"
    "tnwks-ops-photo-archive-upload"     = "TO-READ"
    "tnwks-ops-photo-archive-extend"     = "TO-READ"
    "tnwks-ops-photo-archive-audit"      = "TO-READ"
    "tnwks-ops-photo-archive-restore"    = "TO-READ"
    "budget-action-tnwks-monthly-aws"    = "TO-READ"
  }
}

import {
  to = module.billing.aws_organizations_organization.current
  id = data.aws_organizations_organization.management.id
}

import {
  to = module.aws.aws_acm_certificate.auth_tnwks_us
  id = data.aws_acm_certificate.auth.arn
}

import {
  to = module.aws.aws_cognito_user_pool.tnwks_auth
  id = local.import_user_pool_id
}

import {
  to = module.aws.aws_cognito_user_group.admins
  id = "${local.import_user_pool_id}/admins"
}

import {
  to = module.aws.aws_cognito_user_group.viewers
  id = "${local.import_user_pool_id}/viewers"
}

import {
  to = module.aws.aws_cognito_user_group.agents
  id = "${local.import_user_pool_id}/agents"
}

import {
  to = module.aws.aws_cognito_user_group.wazuh_readers
  id = "${local.import_user_pool_id}/wazuh-readers"
}

import {
  to = module.aws.aws_cognito_user_group.wazuh_admins
  id = "${local.import_user_pool_id}/wazuh-admins"
}

import {
  to = module.aws.aws_cognito_user_group.transcriber
  id = "${local.import_user_pool_id}/transcriber"
}

import {
  to = module.aws.aws_cognito_user_group.household
  id = "${local.import_user_pool_id}/household"
}

import {
  to = module.aws.aws_cognito_user.admin
  id = "${local.import_user_pool_id}/${local.import_cognito_usernames.admin}"
}

import {
  to = module.aws.aws_cognito_user.viewer
  id = "${local.import_user_pool_id}/${local.import_cognito_usernames.viewer}"
}

import {
  to = module.aws.aws_cognito_user.kiosk
  id = "${local.import_user_pool_id}/${local.import_cognito_usernames.kiosk}"
}

import {
  to = module.aws.aws_cognito_user_in_group.admin_in_wazuh_readers
  id = "${local.import_user_pool_id},wazuh-readers,${local.import_cognito_usernames.admin}"
}

import {
  to = module.aws.aws_cognito_user_in_group.admin_in_wazuh_admins
  id = "${local.import_user_pool_id},wazuh-admins,${local.import_cognito_usernames.admin}"
}

import {
  to = module.aws.aws_cognito_user_in_group.admin_in_admins
  id = "${local.import_user_pool_id},admins,${local.import_cognito_usernames.admin}"
}

import {
  to = module.aws.aws_cognito_user_in_group.admin_in_transcriber
  id = "${local.import_user_pool_id},transcriber,${local.import_cognito_usernames.admin}"
}

import {
  to = module.aws.aws_cognito_user_in_group.admin_in_household
  id = "${local.import_user_pool_id},household,${local.import_cognito_usernames.admin}"
}

import {
  to = module.aws.aws_cognito_user_in_group.viewer_in_viewers
  id = "${local.import_user_pool_id},viewers,${local.import_cognito_usernames.viewer}"
}

import {
  to = module.aws.aws_cognito_user_in_group.viewer_in_household
  id = "${local.import_user_pool_id},household,${local.import_cognito_usernames.viewer}"
}

import {
  to = module.aws.aws_cognito_user_in_group.kiosk_in_viewers
  id = "${local.import_user_pool_id},viewers,${local.import_cognito_usernames.kiosk}"
}

import {
  to = module.aws.aws_cognito_resource_server.tnwks_api
  id = "${local.import_user_pool_id}|tnwks-api"
}

import {
  to = module.aws.aws_cognito_user_pool_client.oauth2_proxy
  id = "${local.import_user_pool_id}/${local.import_user_pool_clients["oauth2-proxy"]}"
}

import {
  to = module.aws.aws_cognito_user_pool_client.onboard
  id = "${local.import_user_pool_id}/${local.import_user_pool_clients["onboard"]}"
}

import {
  to = module.aws.aws_cognito_user_pool_client.home_assistant
  id = "${local.import_user_pool_id}/${local.import_user_pool_clients["home-assistant"]}"
}

import {
  to = module.aws.aws_cognito_user_pool_client.mealie
  id = "${local.import_user_pool_id}/${local.import_user_pool_clients["mealie"]}"
}

import {
  to = module.aws.aws_cognito_user_pool_client.immich
  id = "${local.import_user_pool_id}/${local.import_user_pool_clients["immich"]}"
}

import {
  to = module.aws.aws_cognito_user_pool_client.agent_ori
  id = "${local.import_user_pool_id}/${local.import_user_pool_clients["agent-ori"]}"
}

import {
  to = module.aws.aws_cognito_user_pool_domain.tnwks_auth
  id = "auth.tnwks.us"
}

import {
  to = module.aws.aws_iam_policy.ses_sender
  id = data.aws_iam_policy.ses_sender.arn
}

import {
  to = module.aws.aws_iam_user.smtp_user
  id = "smtp_user"
}

import {
  to = module.aws.aws_iam_access_key.smtp_user
  id = one(data.aws_iam_access_keys.smtp_user.access_keys).access_key_id
}

import {
  to = module.aws.aws_iam_user_policy_attachment.test-attach
  id = "smtp_user/${data.aws_iam_policy.ses_sender.arn}"
}

import {
  to = module.aws.aws_rolesanywhere_trust_anchor.tnwks[0]
  id = local.import_ids_to_read["tnwks-ops-ca"]
}

import {
  to = module.aws.aws_iam_role.rolesanywhere_sops[0]
  id = "tnwks-rolesanywhere-sops"
}

import {
  to = module.aws.aws_iam_role_policy.rolesanywhere_sops[0]
  id = "tnwks-rolesanywhere-sops:assume-sops-role"
}

import {
  to = module.aws.aws_rolesanywhere_profile.sops[0]
  id = local.import_ids_to_read["tnwks-ops-sops"]
}

import {
  to = module.aws.aws_iam_role.rolesanywhere_backups[0]
  id = "tnwks-rolesanywhere-backups"
}

import {
  to = module.aws.aws_iam_role_policy.rolesanywhere_backups[0]
  id = "tnwks-rolesanywhere-backups:homelab-backups-bucket"
}

import {
  to = module.aws.aws_rolesanywhere_profile.backups[0]
  id = local.import_ids_to_read["tnwks-ops-backups"]
}

import {
  for_each = local.import_backups_sites
  to       = module.aws.aws_iam_role.rolesanywhere_backups_site[each.key]
  id       = "tnwks-rolesanywhere-backups-${each.key}"
}

import {
  for_each = local.import_backups_sites
  to       = module.aws.aws_iam_role_policy.rolesanywhere_backups_site[each.key]
  id       = "tnwks-rolesanywhere-backups-${each.key}:homelab-backups-bucket-${each.key}"
}

import {
  for_each = local.import_backups_sites
  to       = module.aws.aws_rolesanywhere_profile.backups_site[each.key]
  id       = local.import_ids_to_read["tnwks-ops-backups-${each.key}"]
}

import {
  for_each = local.import_backups_prefixed
  to       = module.aws.aws_iam_role.rolesanywhere_backups_prefixed[each.key]
  id       = "tnwks-rolesanywhere-backups-${each.key}"
}

import {
  for_each = local.import_backups_prefixed
  to       = module.aws.aws_iam_role_policy.rolesanywhere_backups_prefixed[each.key]
  id       = "tnwks-rolesanywhere-backups-${each.key}:homelab-backups-prefix-${each.key}"
}

import {
  for_each = local.import_backups_prefixed
  to       = module.aws.aws_rolesanywhere_profile.backups_prefixed[each.key]
  id       = local.import_ids_to_read["tnwks-ops-backups-${each.key}"]
}

import {
  to = module.aws.aws_s3_bucket.homelab_backups
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_s3_bucket_ownership_controls.homelab_backups
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_s3_bucket_public_access_block.homelab_backups
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_s3_bucket_server_side_encryption_configuration.homelab_backups
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_s3_bucket_versioning.homelab_backups
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_s3_bucket_lifecycle_configuration.homelab_backups
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_s3_bucket_policy.homelab_backups[0]
  id = local.import_backups_bucket
}

import {
  to = module.aws.aws_ses_domain_identity.ses_domain_identity
  id = local.import_ses_domain
}

import {
  to = module.aws.aws_ses_domain_dkim.ses_domain_dkim
  id = local.import_ses_domain
}

import {
  to = module.security.aws_organizations_aws_service_access.cloudtrail
  id = "cloudtrail.amazonaws.com"
}

import {
  to = module.security.aws_cloudtrail.organization
  id = "arn:aws:cloudtrail:us-west-2:${local.import_management_account}:trail/tnwks-organization-trail"
}

import {
  to = module.security.aws_iam_role.audit_management
  id = "tnwks-security-audit"
}

import {
  for_each = local.import_audit_policy_arns
  to       = module.security.aws_iam_role_policy_attachment.audit_management[each.key]
  id       = "tnwks-security-audit/${each.value}"
}

import {
  to = module.security.aws_iam_role_policy.audit_management_additions
  id = "tnwks-security-audit:audit-additions"
}

import {
  to = module.security.aws_iam_role.rolesanywhere_audit[0]
  id = "tnwks-rolesanywhere-security-audit"
}

import {
  for_each = local.import_audit_policy_arns
  to       = module.security.aws_iam_role_policy_attachment.rolesanywhere_audit[each.key]
  id       = "tnwks-rolesanywhere-security-audit/${each.value}"
}

import {
  to = module.security.aws_iam_role_policy.rolesanywhere_audit_additions[0]
  id = "tnwks-rolesanywhere-security-audit:audit-additions"
}

import {
  to = module.security.aws_iam_role_policy.rolesanywhere_audit_assume[0]
  id = "tnwks-rolesanywhere-security-audit:assume-management-audit-role"
}

import {
  to = module.security.aws_rolesanywhere_profile.audit[0]
  id = local.import_ids_to_read["tnwks-ops-security-audit"]
}

import {
  to = module.security.aws_iam_role.rolesanywhere_trail[0]
  id = "tnwks-rolesanywhere-security-trail"
}

import {
  to = module.security.aws_iam_role_policy.rolesanywhere_trail[0]
  id = "tnwks-rolesanywhere-security-trail:trail-bucket-read"
}

import {
  to = module.security.aws_rolesanywhere_profile.trail[0]
  id = local.import_ids_to_read["tnwks-ops-security-trail"]
}

import {
  to = module.security.aws_s3_bucket.trail
  id = local.import_trail_bucket
}

import {
  to = module.security.aws_s3_bucket_ownership_controls.trail
  id = local.import_trail_bucket
}

import {
  to = module.security.aws_s3_bucket_public_access_block.trail
  id = local.import_trail_bucket
}

import {
  to = module.security.aws_s3_bucket_server_side_encryption_configuration.trail
  id = local.import_trail_bucket
}

import {
  to = module.security.aws_s3_bucket_lifecycle_configuration.trail
  id = local.import_trail_bucket
}

import {
  to = module.security.aws_s3_bucket_policy.trail
  id = local.import_trail_bucket
}

import {
  for_each = local.import_photo_archive_roles
  to       = module.photo_archive.aws_iam_role.rolesanywhere[each.key]
  id       = "tnwks-rolesanywhere-photo-archive-${each.key}"
}

import {
  for_each = local.import_photo_archive_roles
  to       = module.photo_archive.aws_iam_role_policy.rolesanywhere[each.key]
  id       = "tnwks-rolesanywhere-photo-archive-${each.key}:photo-archive-${each.key}"
}

import {
  for_each = local.import_photo_archive_roles
  to       = module.photo_archive.aws_rolesanywhere_profile.rolesanywhere[each.key]
  id       = local.import_ids_to_read["tnwks-ops-photo-archive-${each.key}"]
}

import {
  to = module.photo_archive.aws_s3_bucket.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_ownership_controls.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_public_access_block.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_server_side_encryption_configuration.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_versioning.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_object_lock_configuration.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_lifecycle_configuration.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_policy.archive
  id = local.import_archive_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket.inventory
  id = local.import_inventory_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_ownership_controls.inventory
  id = local.import_inventory_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_public_access_block.inventory
  id = local.import_inventory_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_server_side_encryption_configuration.inventory
  id = local.import_inventory_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_lifecycle_configuration.inventory
  id = local.import_inventory_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_policy.inventory
  id = local.import_inventory_bucket
}

import {
  to = module.photo_archive.aws_s3_bucket_inventory.archive
  id = "${local.import_archive_bucket}:weekly-all-versions"
}

import {
  to = module.billing.aws_budgets_budget.monthly
  id = "${local.import_management_account}:tnwks-monthly-aws"
}

import {
  to = module.billing.aws_organizations_policy.restrict_provisioning
  id = local.import_restrict_provisioning_policy_id
}

import {
  to = module.billing.aws_iam_role.budget_action
  id = "tnwks-budget-action"
}

import {
  to = module.billing.aws_iam_role_policy.budget_action
  id = "tnwks-budget-action:tnwks-budget-provisioning-policy"
}

import {
  to = module.billing.aws_budgets_budget_action.restrict_provisioning
  id = "${local.import_management_account}:${local.import_ids_to_read["budget-action-tnwks-monthly-aws"]}:tnwks-monthly-aws"
}

import {
  to = module.billing.aws_ce_cost_allocation_tag.this["tnwks:app"]
  id = "tnwks:app"
}

import {
  to = module.billing.aws_iam_openid_connect_provider.github
  id = data.aws_iam_openid_connect_provider.github.arn
}

import {
  to = module.billing.aws_iam_role.budget_reader
  id = "tnwks-grafana-budget-reader"
}

import {
  to = module.billing.aws_iam_role_policy.budget_reader
  id = "tnwks-grafana-budget-reader:tnwks-grafana-budget-reader"
}
