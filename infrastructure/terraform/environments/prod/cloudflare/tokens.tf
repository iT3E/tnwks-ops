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
  }
}
