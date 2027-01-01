variable "account_id" {
  type = string
}

variable "domain" {
  type = string
}

variable "enable_default_firewall_rules" {
  type    = bool
  default = true
}

variable "dns_entries" {
  type = list(object({
    id       = optional(string)
    name     = string,
    value    = string,
    type     = optional(string, "A"),
    proxied  = optional(bool, true),
    priority = optional(number, 0),
    ttl      = optional(number, 1)
  }))
  default = []
}

# The type declares each attribute that a rule can carry. A variable of object type drops each attribute that it does
# not declare, and the plan then removes that field from the live rule, also right after an import (effort 0018,
# OBS-022, and the cloudflare_ruleset docs).
variable "waf_custom_rules" {
  type = list(object({
    enabled     = bool
    description = string
    expression  = string
    action      = string
    ref         = optional(string)
    action_parameters = optional(object({
      id       = optional(string)
      phases   = optional(list(string))
      products = optional(list(string))
      ruleset  = optional(string)
      rulesets = optional(list(string))
      rules    = optional(map(list(string)))
    }))
    logging = optional(object({
      enabled = optional(bool)
    }))
    ratelimit = optional(object({
      characteristics     = list(string)
      period              = number
      requests_per_period = optional(number)
      mitigation_timeout  = optional(number)
      counting_expression = optional(string)
    }))
  }))
  default = []
}

variable "tunnel_id" {
  description = "cloudflared tunnel ID that ingress.<domain> points at (tunnel-dns.tf). Needed when tunnel_public_hosts is set."
  type        = string
  default     = null
  sensitive   = true
}
variable "tunnel_public_hosts" {
  description = "Public app names (keys) served through the tunnel, each a proxied CNAME to ingress.<domain>."
  type        = set(string)
  default     = []
}
variable "tunnel_host_names" {
  description = "Real names for keys in tunnel_public_hosts whose name is a secret (key -> name)."
  type        = map(string)
  default     = {}
  sensitive   = true
}

variable "zone_settings" {
  description = "Zone settings of this zone only (setting id -> value), merged over the list in zone-settings.tf."
  type        = map(string)
  default     = {}
}
