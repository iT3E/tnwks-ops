## ---------------------------------------------------------------------------------------------------------------------
## TOKENS
## The provider token and the DDNS token of this root (effort 0018 in tnwks-coe: rotation rows 7 and 8, Q5 b). The
## token_editor alias (providers.tf) manages them, so the token that can make tokens is in no state. They are root
## resources because the approved residual list of the first apply names these addresses (plan-gate.toml). Each new
## value is a sensitive output (outputs.tf), which the owner moves into SOPS by hand.
## ---------------------------------------------------------------------------------------------------------------------

data "cloudflare_api_token_permission_groups_list" "zone" {
  provider = cloudflare.token_editor
  scope    = "com.cloudflare.api.account.zone"
}

locals {
  # Permission group name -> IDs. A name that the API does not return stops the plan, and so does a name that it
  # returns twice (one() below).
  permission_groups = {
    for group in data.cloudflare_api_token_permission_groups_list.zone.result : group.name => group.id...
  }

  # The provider token: zone rights on the 4 zones of this root, and no right on tokens or on the account.
  provider_token_permissions = [
    "Zone Write",
    "Zone Settings Write",
    "DNS Write",
    "SSL and Certificates Write",
    "Zone WAF Write",
  ]

  provider_token_zone_ids = [
    module.cf_domain_1.zone_id,
    module.cf_domain_2.zone_id,
    module.cf_domain_3.zone_id,
    module.cf_domain_4.zone_id,
  ]

  # The DDNS token: DNS Write on one zone, the zone of the DDNS record. It is the zone_id of local.ddns in
  # prod/mikrotik, whose router script updates that record with this token.
  ddns_zone_id = "42d48ba8c41db9079e8eed11ef0250cb"

  ddns_token_policies = [{
    effect            = "allow"
    permission_groups = [{ id = one(local.permission_groups["DNS Write"]) }]
    resources         = jsonencode({ "com.cloudflare.api.account.zone.${local.ddns_zone_id}" = "*" })
  }]

  # F2 and F3 of effort 0018, open until the owner gives them (O8): who owns the old DDNS token, user or account, and
  # its ID from the token list of that owner (not secret). Until both are set, a precondition of
  # cloudflare_api_token.ddns stops the plan.
  old_ddns_token = {
    owner = "F2-OPEN" # "user" or "account"
    id    = "F3-OPEN"
  }
}

resource "cloudflare_api_token" "provider" {
  provider = cloudflare.token_editor
  name     = "tnwks-ops prod/cloudflare provider"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in local.provider_token_permissions : { id = one(local.permission_groups[name]) }]
    resources         = jsonencode({ for id in local.provider_token_zone_ids : "com.cloudflare.api.account.zone.${id}" => "*" })
  }]
}

resource "cloudflare_api_token" "ddns" {
  provider = cloudflare.token_editor
  name     = "tnwks-ops router DDNS"
  policies = local.ddns_token_policies

  lifecycle {
    precondition {
      condition     = contains(local.provider_token_zone_ids, local.ddns_zone_id)
      error_message = "The DDNS zone must be one of the 4 zones of this root."
    }

    precondition {
      condition     = contains(["user", "account"], local.old_ddns_token.owner) && can(regex("^[0-9a-f]{32}$", local.old_ddns_token.id))
      error_message = "F2 and F3 of effort 0018 are open: set local.old_ddns_token, so that the first apply imports the old DDNS token."
    }
  }
}

## The old DDNS token, imported only so that a later change of this root destroys it (task 5.6, Q4), on the day of the
## first apply of prod/mikrotik. ignore_changes = all: the import takes the live token as it is, and this config never
## updates it. Only the block of the owner that F2 names has an instance.

resource "cloudflare_api_token" "ddns_old" {
  count    = local.old_ddns_token.owner == "user" ? 1 : 0
  provider = cloudflare.token_editor
  name     = "old DDNS token"
  policies = local.ddns_token_policies

  lifecycle {
    ignore_changes = all
  }
}

resource "cloudflare_account_token" "ddns_old" {
  count      = local.old_ddns_token.owner == "account" ? 1 : 0
  provider   = cloudflare.token_editor
  account_id = data.sops_file.secrets.data["cf_account_id"]
  name       = "old DDNS token"
  policies   = local.ddns_token_policies

  lifecycle {
    ignore_changes = all
  }
}

import {
  for_each = local.old_ddns_token.owner == "user" ? toset([local.old_ddns_token.id]) : toset([])
  to       = cloudflare_api_token.ddns_old[0]
  id       = each.key
}

import {
  for_each = local.old_ddns_token.owner == "account" ? toset([local.old_ddns_token.id]) : toset([])
  to       = cloudflare_account_token.ddns_old[0]
  id       = "${data.sops_file.secrets.data["cf_account_id"]}/${each.key}"
}
