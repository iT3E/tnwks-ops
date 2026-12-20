#########################
#########################

#####################################
##                                 ##
##           cf_domain_1           ##
##                                 ##
#####################################

module "cf_domain_1" {
  source     = "../../../modules/cloudflare"
  domain     = data.sops_file.secrets.data["cf_domain_1"]
  account_id = data.sops_file.secrets.data["cf_account_id"]

  # Public apps behind the cloudflared tunnel (modules/cloudflare/tunnel-dns.tf).
  # "unlisted" is the one whose name is a secret (SECRET_PREFIX on the clusters).
  tunnel_id = data.sops_file.secrets.data["cf_domain_1_tunnel_id"]
  tunnel_public_hosts = [
    # The household Control UI and the sandbox origin of its widgets
    # (kubernetes/apps/ai/agents/household/agent/app/ingress-public.yaml).
    "agents",
    "agents-sandbox",
    "analytics",
    "bitwarden",
    "echo-server",
    "faro",
    "flux-webhook",
    "hass",
    "invite",
    "jellyfin",
    "oauth2",
    "onboard",
    "recipes",
    "request",
    "requests",
    "sites",
    # Tesla Fleet public key (home-assistant, tesla-key controller).
    "tesla",
    "unlisted",
  ]
  tunnel_host_names = { unlisted = data.sops_file.secrets.data["cf_domain_1_secret_host"] }

  dns_entries = [
    # Generic settings
    {
      name  = "_dmarc"
      value = "v=DMARC1; p=quarantine;"
      type  = "TXT"
    },
    # SES settings
    {
      id       = "ses_mx_1"
      name     = "mail"
      priority = 10
      value    = "feedback-smtp.us-west-2.amazonses.com"
      type     = "MX"
    },
    {
      id       = "ses_mx_2"
      name     = data.sops_file.secrets.data["cf_domain_1"]
      priority = 10
      value    = "inbound-smtp.us-west-2.amazonaws.com"
      type     = "MX"
    },
    {
      id    = "ses_validate"
      name  = "_amazonses"
      value = "V/1P5rhPpHNwnye71w8WxzjCmFyL7KDapKFmVY8nbiA="
      type  = "TXT"
    },
    {
      id    = "ses_spf"
      name  = "mail"
      value = "v=spf1 include:amazonses.com ~all"
      type  = "TXT"
    },
    {
      id    = "unms"
      name  = "unms"
      value = data.sops_file.secrets.data["cf_domain_1_aws_eip_unms"]
      type  = "A"
    },
    {
      name  = "ipv4"
      value = data.sops_file.secrets.data["cf_domain_1"]
      type  = "CNAME"
    },
    {
      id      = "dkim1"
      proxied = false
      name    = "ys7i3eaaalsfrw2i4rsp3xldunp2tolm._domainkey.tnwks.us"
      value   = "ys7i3eaaalsfrw2i4rsp3xldunp2tolm.dkim.amazonses.com"
      type    = "CNAME"
    },
    {
      id      = "dkim2"
      proxied = false
      name    = "c6sfao5fu2qj7nvqldbg3xiolwrcvciv._domainkey.tnwks.us"
      value   = "c6sfao5fu2qj7nvqldbg3xiolwrcvciv.dkim.amazonses.com"
      type    = "CNAME"
    },
    {
      id      = "dkim3"
      proxied = false
      name    = "63kkuuq7bcccxechn2ogtp7ts7beltmy._domainkey.tnwks.us"
      value   = "63kkuuq7bcccxechn2ogtp7ts7beltmy.dkim.amazonses.com"
      type    = "CNAME"
    },
    # Apex placeholder A record. Cognito custom-domain creation refuses to
    # proceed when the parent zone has no A record at the apex; a documentation
    # IP (RFC 5737) satisfies the check without conflicting with anything.
    {
      id      = "apex_placeholder"
      name    = data.sops_file.secrets.data["cf_domain_1"]
      value   = "192.0.2.1"
      type    = "A"
      proxied = false
    },
    # ACM DNS validation for the auth.tnwks.us cert (us-east-1) backing the
    # Cognito custom domain. Validation values were emitted by the prod AWS
    # workspace as auth_acm_validation_records.
    {
      id      = "acm_auth_tnwks_validation"
      name    = "_5e54535c3306e92b67d89fc23dc5cc03.auth.tnwks.us"
      value   = "_1437828207dd71206b7612bed3acfdaf.jkddzztszm.acm-validations.aws"
      type    = "CNAME"
      proxied = false
    },
    # auth.tnwks.us → Cognito custom-domain CloudFront distribution. Value
    # comes from the prod AWS workspace output
    # cognito_custom_domain_cloudfront_distribution. Must not be proxied:
    # Cloudflare's proxy would terminate TLS with the wrong cert (Cloudflare's,
    # not the auth.tnwks.us ACM cert ATTACHED to the CloudFront distro).
    {
      id      = "cognito_custom_domain"
      name    = "auth.tnwks.us"
      value   = "d2sskyx0g75op2.cloudfront.net"
      type    = "CNAME"
      proxied = false
    },
    # *.internal.tnwks.us exists only on the LAN (the router's static records). The router answers A for those
    # names itself but forwards AAAA here, and NXDOMAIN made musl (Alpine) resolvers treat the whole name as
    # missing. This wildcard makes the name exist publicly with no A/AAAA, so the answer is NODATA and the A record
    # wins. It reveals nothing the *.internal.tnwks.us certificate doesn't. Last in the list: entries are keyed by
    # position.
    {
      id      = "internal_nodata"
      name    = "*.internal.tnwks.us"
      value   = "\"LAN-only names; resolved by the home router\""
      type    = "TXT"
      proxied = false
    },
  ]

  waf_custom_rules = [
    {
      # Tesla Fleet: Tesla's servers fetch the public key of the Home
      # Assistant integration (home-assistant, tesla-key controller) from
      # this one path, so the bot and country blocks below skip it.
      enabled           = true
      description       = "Skip the custom rules for the Tesla Fleet public key"
      expression        = "(starts_with(http.host, \"tesla.\") and http.request.uri.path eq \"/.well-known/appspecific/com.tesla.3p.public-key.pem\" and http.request.method in {\"GET\" \"HEAD\"})"
      action            = "skip"
      action_parameters = { ruleset = "current" }
      logging           = { enabled = true }
    },
    {
      enabled     = true
      description = "Firewall rule to block bots and threats determined by CF"
      expression  = "(cf.client.bot) or (cf.threat_score gt 14)"
      action      = "block"
    },
    {
      enabled     = true
      description = "Firewall rule to block all countries except US"
      expression  = "(ip.geoip.country ne \"US\")"
      action      = "block"
    },
  ]
}

#####################################
##                                 ##
##           cf_domain_2           ##
##                                 ##
#####################################

module "cf_domain_2" {
  source     = "../../../modules/cloudflare"
  domain     = data.sops_file.secrets.data["cf_domain_2"]
  account_id = data.sops_file.secrets.data["cf_account_id"]

  dns_entries = [
    # WIP
    {
      name  = data.sops_file.secrets.data["cf_domain_2"]
      value = data.sops_file.secrets.data["cf_domain_1"]
      type  = "CNAME"
    },
  ]

  waf_custom_rules = [
    {
      enabled     = true
      description = "Firewall rule to block bots and threats determined by CF"
      expression  = "(cf.client.bot) or (cf.threat_score gt 14)"
      action      = "block"
    },
    {
      enabled     = true
      description = "Firewall rule to block all countries except US"
      expression  = "(ip.geoip.country ne \"US\")"
      action      = "block"
    },
  ]
}


#####################################
##                                 ##
##           cf_domain_3           ##
##                                 ##
#####################################

module "cf_domain_3" {
  source     = "../../../modules/cloudflare"
  domain     = data.sops_file.secrets.data["cf_domain_3"]
  account_id = data.sops_file.secrets.data["cf_account_id"]

  dns_entries = [
    # Generic settings
    {
      name  = data.sops_file.secrets.data["cf_domain_3"]
      value = data.sops_file.secrets.data["cf_domain_3_cloudfront"]
      type  = "CNAME"
    },
  ]

  waf_custom_rules = [
    {
      enabled     = true
      description = "Firewall rule to block bots and threats determined by CF"
      expression  = "(cf.client.bot) or (cf.threat_score gt 14)"
      action      = "block"
    },
    {
      enabled     = true
      description = "Firewall rule to block all countries except US"
      expression  = "(ip.geoip.country ne \"US\")"
      action      = "block"
    },
  ]
}

#####################################
##                                 ##
##           cf_domain_4           ##
##                                 ##
#####################################

module "cf_domain_4" {
  source     = "../../../modules/cloudflare"
  domain     = data.sops_file.secrets.data["cf_domain_4"]
  account_id = data.sops_file.secrets.data["cf_account_id"]

  dns_entries = [
    # Generic settings
    {
      name  = "status"
      value = "ingress.${data.sops_file.secrets.data["cf_domain_1"]}"
      type  = "CNAME"
    },
  ]

  waf_custom_rules = [
    {
      enabled     = true
      description = "Firewall rule to block bots and threats determined by CF"
      expression  = "(cf.client.bot) or (cf.threat_score gt 14)"
      action      = "block"
    },
    {
      enabled     = true
      description = "Firewall rule to block all countries except US"
      expression  = "(ip.geoip.country ne \"US\")"
      action      = "block"
    },
  ]
}
