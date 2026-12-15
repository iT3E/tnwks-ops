## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## The rebuild of the state of this root (effort 0018 in tnwks-coe, Design Doc 4.1.6): each live object of the 4 zones
## imports into its address, so that the first apply changes nothing but the 2 new tokens of tokens.tf. Each import ID
## comes from a read-only data source of the provider, and none is written here. An ID that the lookup cannot resolve
## becomes "unresolved", and the import of that address then fails the plan. The zone setting imports of the
## cloudflare v4 -> v5 migration (PR 963) are part of this file. Safe to delete once applied.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  # The key of each zone module is also the SOPS key of its domain.
  import_zone_keys = toset(["cf_domain_1", "cf_domain_2", "cf_domain_3", "cf_domain_4"])

  import_zone_ids = { for key, zone in data.cloudflare_zone.import : key => zone.id }

  # The custom WAF ruleset of each zone: the one that modules/cloudflare/waf.tf manages.
  import_waf_ruleset_ids = {
    for key, zone in data.cloudflare_rulesets.import : key => try(coalesce(one([
      for ruleset in zone.rulesets : ruleset.id if ruleset.kind == "zone" && ruleset.phase == "http_request_firewall_custom"
    ])), "unresolved")
  }

  # "<zone key>|<type>|<full name>" -> the live records of that zone with that type and name.
  import_live_records = {
    for record in flatten([
      for key, zone in data.cloudflare_dns_records.import : [
        for live in zone.result : { key = lower("${key}|${live.type}|${live.name}"), id = live.id, content = live.content }
      ]
    ]) : record.key => record...
  }

  # The records that each zone module manages (its dns_record_lookup output), by zone key.
  import_wanted_records = {
    cf_domain_1 = module.cf_domain_1.dns_record_lookup
    cf_domain_2 = module.cf_domain_2.dns_record_lookup
    cf_domain_3 = module.cf_domain_3.dns_record_lookup
    cf_domain_4 = module.cf_domain_4.dns_record_lookup
  }

  # "<zone key>|<resource>|<instance key>" -> the import ID "<zone ID>/<record ID>". A type and name with one live
  # record takes it; with more, the one whose content matches; with none, or still more than one, "unresolved".
  import_record_ids = {
    for wanted in flatten([
      for zone_key, resources in local.import_wanted_records : [
        for resource, instances in resources : [
          for instance, record in instances : {
            key  = "${zone_key}|${resource}|${instance}"
            zone = zone_key
            live = try(local.import_live_records[lower("${zone_key}|${record.type}|${record.name}")], [])
            want = record.content
          }
        ]
      ]
    ]) : wanted.key => join("/", [
      local.import_zone_ids[wanted.zone],
      try(coalesce(one([for live in wanted.live : live.id if length(wanted.live) == 1 || live.content == wanted.want])), "unresolved"),
    ])
  }
}

data "cloudflare_zone" "import" {
  for_each = local.import_zone_keys

  filter = {
    name    = data.sops_file.secrets.data[each.key]
    account = { id = data.sops_file.secrets.data["cf_account_id"] }
  }
}

data "cloudflare_dns_records" "import" {
  for_each = local.import_zone_keys
  zone_id  = local.import_zone_ids[each.key]
}

data "cloudflare_rulesets" "import" {
  for_each = local.import_zone_keys
  zone_id  = local.import_zone_ids[each.key]
}

#####################################
##                                 ##
##           cf_domain_1           ##
##                                 ##
#####################################

import {
  to = module.cf_domain_1.cloudflare_zone.zone
  id = local.import_zone_ids.cf_domain_1
}

import {
  for_each = toset(module.cf_domain_1.zone_setting_ids)
  to       = module.cf_domain_1.cloudflare_zone_setting.this[each.key]
  id       = "${local.import_zone_ids.cf_domain_1}/${each.key}"
}

import {
  to = module.cf_domain_1.cloudflare_universal_ssl_setting.this
  id = local.import_zone_ids.cf_domain_1
}

import {
  to = module.cf_domain_1.cloudflare_ruleset.waf_custom_rules
  id = "zones/${local.import_zone_ids.cf_domain_1}/${local.import_waf_ruleset_ids.cf_domain_1}"
}

import {
  for_each = toset(keys(module.cf_domain_1.dns_record_lookup.dns_records))
  to       = module.cf_domain_1.cloudflare_dns_record.dns_records[each.key]
  id       = local.import_record_ids["cf_domain_1|dns_records|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_1.dns_record_lookup.tunnel_ingress))
  to       = module.cf_domain_1.cloudflare_dns_record.tunnel_ingress[0]
  id       = local.import_record_ids["cf_domain_1|tunnel_ingress|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_1.dns_record_lookup.tunnel_public))
  to       = module.cf_domain_1.cloudflare_dns_record.tunnel_public[each.key]
  id       = local.import_record_ids["cf_domain_1|tunnel_public|${each.key}"]
}

#####################################
##                                 ##
##           cf_domain_2           ##
##                                 ##
#####################################

import {
  to = module.cf_domain_2.cloudflare_zone.zone
  id = local.import_zone_ids.cf_domain_2
}

import {
  for_each = toset(module.cf_domain_2.zone_setting_ids)
  to       = module.cf_domain_2.cloudflare_zone_setting.this[each.key]
  id       = "${local.import_zone_ids.cf_domain_2}/${each.key}"
}

import {
  to = module.cf_domain_2.cloudflare_universal_ssl_setting.this
  id = local.import_zone_ids.cf_domain_2
}

import {
  to = module.cf_domain_2.cloudflare_ruleset.waf_custom_rules
  id = "zones/${local.import_zone_ids.cf_domain_2}/${local.import_waf_ruleset_ids.cf_domain_2}"
}

import {
  for_each = toset(keys(module.cf_domain_2.dns_record_lookup.dns_records))
  to       = module.cf_domain_2.cloudflare_dns_record.dns_records[each.key]
  id       = local.import_record_ids["cf_domain_2|dns_records|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_2.dns_record_lookup.tunnel_ingress))
  to       = module.cf_domain_2.cloudflare_dns_record.tunnel_ingress[0]
  id       = local.import_record_ids["cf_domain_2|tunnel_ingress|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_2.dns_record_lookup.tunnel_public))
  to       = module.cf_domain_2.cloudflare_dns_record.tunnel_public[each.key]
  id       = local.import_record_ids["cf_domain_2|tunnel_public|${each.key}"]
}

#####################################
##                                 ##
##           cf_domain_3           ##
##                                 ##
#####################################

import {
  to = module.cf_domain_3.cloudflare_zone.zone
  id = local.import_zone_ids.cf_domain_3
}

import {
  for_each = toset(module.cf_domain_3.zone_setting_ids)
  to       = module.cf_domain_3.cloudflare_zone_setting.this[each.key]
  id       = "${local.import_zone_ids.cf_domain_3}/${each.key}"
}

import {
  to = module.cf_domain_3.cloudflare_universal_ssl_setting.this
  id = local.import_zone_ids.cf_domain_3
}

import {
  to = module.cf_domain_3.cloudflare_ruleset.waf_custom_rules
  id = "zones/${local.import_zone_ids.cf_domain_3}/${local.import_waf_ruleset_ids.cf_domain_3}"
}

import {
  for_each = toset(keys(module.cf_domain_3.dns_record_lookup.dns_records))
  to       = module.cf_domain_3.cloudflare_dns_record.dns_records[each.key]
  id       = local.import_record_ids["cf_domain_3|dns_records|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_3.dns_record_lookup.tunnel_ingress))
  to       = module.cf_domain_3.cloudflare_dns_record.tunnel_ingress[0]
  id       = local.import_record_ids["cf_domain_3|tunnel_ingress|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_3.dns_record_lookup.tunnel_public))
  to       = module.cf_domain_3.cloudflare_dns_record.tunnel_public[each.key]
  id       = local.import_record_ids["cf_domain_3|tunnel_public|${each.key}"]
}

#####################################
##                                 ##
##           cf_domain_4           ##
##                                 ##
#####################################

import {
  to = module.cf_domain_4.cloudflare_zone.zone
  id = local.import_zone_ids.cf_domain_4
}

import {
  for_each = toset(module.cf_domain_4.zone_setting_ids)
  to       = module.cf_domain_4.cloudflare_zone_setting.this[each.key]
  id       = "${local.import_zone_ids.cf_domain_4}/${each.key}"
}

import {
  to = module.cf_domain_4.cloudflare_universal_ssl_setting.this
  id = local.import_zone_ids.cf_domain_4
}

import {
  to = module.cf_domain_4.cloudflare_ruleset.waf_custom_rules
  id = "zones/${local.import_zone_ids.cf_domain_4}/${local.import_waf_ruleset_ids.cf_domain_4}"
}

import {
  for_each = toset(keys(module.cf_domain_4.dns_record_lookup.dns_records))
  to       = module.cf_domain_4.cloudflare_dns_record.dns_records[each.key]
  id       = local.import_record_ids["cf_domain_4|dns_records|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_4.dns_record_lookup.tunnel_ingress))
  to       = module.cf_domain_4.cloudflare_dns_record.tunnel_ingress[0]
  id       = local.import_record_ids["cf_domain_4|tunnel_ingress|${each.key}"]
}

import {
  for_each = toset(keys(module.cf_domain_4.dns_record_lookup.tunnel_public))
  to       = module.cf_domain_4.cloudflare_dns_record.tunnel_public[each.key]
  id       = local.import_record_ids["cf_domain_4|tunnel_public|${each.key}"]
}
