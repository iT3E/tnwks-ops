#####################################
##                                 ##
##               WAF               ##
##                                 ##
#####################################

resource "cloudflare_ruleset" "waf_custom_rules" {
  zone_id = cloudflare_zone.zone.id
  name    = "Zone custom WAF ruleset"
  kind    = "zone"
  phase   = "http_request_firewall_custom"

  # v5: rules is a list attribute instead of repeated blocks. Each attribute of the
  # variable passes through, so a rule keeps each field that it has.
  rules = [
    for rule in var.waf_custom_rules : {
      enabled           = rule.enabled
      description       = rule.description
      expression        = rule.expression
      action            = rule.action
      ref               = rule.ref
      action_parameters = rule.action_parameters
      logging           = rule.logging
      ratelimit         = rule.ratelimit
    }
  ]
}
