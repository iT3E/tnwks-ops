## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## The handoffs of effort 0018 (contract C7): the owner reads each new token with terraform output and his SSO login,
## and writes it into SOPS by hand. The CI apply job prints no output.
## ---------------------------------------------------------------------------------------------------------------------

output "provider_api_token" {
  description = "The provider token of this root. The owner writes it to cloudflare_api_token in credentials.sops.yaml."
  value       = cloudflare_api_token.provider.value
  sensitive   = true
}

output "ddns_api_token" {
  description = "The DDNS token of the router. The owner writes it to ddns_credential in the SOPS file of prod/mikrotik."
  value       = cloudflare_api_token.ddns.value
  sensitive   = true
}
