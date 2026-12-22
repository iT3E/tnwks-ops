## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## Re-exported by the calling environment.
## ---------------------------------------------------------------------------------------------------------------------

output "auth_acm_certificate_arn" {
  description = "ARN of the us-east-1 ACM cert for auth.tnwks.us. Consumed by aws_cognito_user_pool_domain in a follow-up apply."
  value       = aws_acm_certificate.auth_tnwks_us.arn
}

output "auth_acm_validation_records" {
  description = "DNS validation CNAMEs to add in the cloudflare workspace so ACM can issue the cert."
  value = [
    for o in aws_acm_certificate.auth_tnwks_us.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}

output "cognito_agent_client_id" {
  description = "App client ID for the Ori agent."
  value       = aws_cognito_user_pool_client.agent_ori.id
}

output "cognito_agent_client_secret" {
  description = "App client secret for the Ori agent."
  value       = aws_cognito_user_pool_client.agent_ori.client_secret
  sensitive   = true
}

output "cognito_custom_domain_cloudfront_distribution" {
  description = "CloudFront distribution Cognito assigns to the custom domain. Consumed by the cloudflare workspace as the CNAME target for auth.tnwks.us."
  value       = aws_cognito_user_pool_domain.tnwks_auth.cloudfront_distribution
}

output "cognito_home_assistant_client_id" {
  description = "App client ID for Home Assistant (hass-oidc-auth). Public value — copied into kubernetes/apps/home-automation/home-assistant/app/helmrelease.yaml."
  value       = aws_cognito_user_pool_client.home_assistant.id
}

output "cognito_hosted_ui_domain" {
  description = "Fully-qualified hosted UI domain."
  value       = aws_cognito_user_pool_domain.tnwks_auth.domain
}

output "cognito_immich_client_id" {
  description = "App client ID for Immich (built-in OAuth)."
  value       = aws_cognito_user_pool_client.immich.id
}

output "cognito_immich_client_secret" {
  description = "App client secret for Immich. Copied into the immich Secret (SOPS) in kubernetes/apps/selfhosted/immich/app."
  value       = aws_cognito_user_pool_client.immich.client_secret
  sensitive   = true
}

output "cognito_mealie_client_id" {
  description = "App client ID for Mealie (built-in OIDC)."
  value       = aws_cognito_user_pool_client.mealie.id
}

output "cognito_mealie_client_secret" {
  description = "App client secret for Mealie. Copied into the mealie Secret (SOPS) in kubernetes/apps/production/mealie/app."
  value       = aws_cognito_user_pool_client.mealie.client_secret
  sensitive   = true
}

output "cognito_oauth2_proxy_client_id" {
  description = "App client ID for oauth2-proxy."
  value       = aws_cognito_user_pool_client.oauth2_proxy.id
}

output "cognito_oauth2_proxy_client_secret" {
  description = "App client secret for oauth2-proxy."
  value       = aws_cognito_user_pool_client.oauth2_proxy.client_secret
  sensitive   = true
}

output "cognito_onboard_client_id" {
  description = "App client ID for the static onboarding site (onboard.tnwks.us). Public value — copied into kubernetes/apps/auth/onboard/app/static/config.js."
  value       = aws_cognito_user_pool_client.onboard.id
}

output "cognito_user_pool_arn" {
  description = "Cognito user pool ARN."
  value       = aws_cognito_user_pool.tnwks_auth.arn
}

output "cognito_user_pool_endpoint" {
  description = "OIDC issuer URL for oauth2-proxy."
  value       = "https://${aws_cognito_user_pool.tnwks_auth.endpoint}"
}

output "cognito_user_pool_id" {
  description = "Cognito user pool ID."
  value       = aws_cognito_user_pool.tnwks_auth.id
}

output "smtp_username" {
  value = aws_iam_access_key.smtp_user.id
}

output "smtp_password" {
  value     = aws_iam_access_key.smtp_user.ses_smtp_password_v4
  sensitive = true
}

output "rolesanywhere_trust_anchor_arn" {
  description = "Roles Anywhere trust anchor ARN (aws_signing_helper --trust-anchor-arn)."
  value       = one(aws_rolesanywhere_trust_anchor.tnwks[*].arn)
}

output "rolesanywhere_sops_profile_arn" {
  description = "Roles Anywhere profile ARN for SOPS sessions (aws_signing_helper --profile-arn)."
  value       = one(aws_rolesanywhere_profile.sops[*].arn)
}

output "rolesanywhere_sops_role_arn" {
  description = "Role Roles Anywhere sessions assume (aws_signing_helper --role-arn)."
  value       = one(aws_iam_role.rolesanywhere_sops[*].arn)
}

output "cognito_kiosk_temp_password" {
  description = "First-sign-in password for the kiosk user (Cognito makes it choose a new one and enroll MFA then)."
  value       = random_password.kiosk_temp.result
  sensitive   = true
}

output "homelab_backups_bucket" {
  description = "S3 bucket for homelab-wsl backups (cnpg/, kopiur/)."
  value       = aws_s3_bucket.homelab_backups.bucket
}

output "rolesanywhere_backups_profile_arn" {
  description = "Roles Anywhere profile for the homelab-wsl backup credential refresher."
  value       = one(aws_rolesanywhere_profile.backups[*].arn)
}

output "rolesanywhere_backups_role_arn" {
  description = "Role the homelab-wsl backup tools assume through Roles Anywhere."
  value       = one(aws_iam_role.rolesanywhere_backups[*].arn)
}

output "rolesanywhere_backups_site_profile_arns" {
  description = "Roles Anywhere profile per backup site (rolesanywhere_backups_sites)."
  value       = { for k, p in aws_rolesanywhere_profile.backups_site : k => p.arn }
}

output "rolesanywhere_backups_site_role_arns" {
  description = "Role per backup site, assumed through Roles Anywhere."
  value       = { for k, r in aws_iam_role.rolesanywhere_backups_site : k => r.arn }
}

output "rolesanywhere_backups_prefixed_profile_arns" {
  description = "Roles Anywhere profile per prefixed backup role (rolesanywhere_backups_prefixed)."
  value       = { for k, p in aws_rolesanywhere_profile.backups_prefixed : k => p.arn }
}

output "rolesanywhere_backups_prefixed_role_arns" {
  description = "Prefixed backup role per name, assumed through Roles Anywhere."
  value       = { for k, r in aws_iam_role.rolesanywhere_backups_prefixed : k => r.arn }
}

output "rolesanywhere_sops_seal_profile_arn" {
  description = "Roles Anywhere profile ARN for sessions of the seal."
  value       = one(aws_rolesanywhere_profile.sops_seal[*].arn)
}

output "rolesanywhere_sops_seal_role_arn" {
  description = "Role that Roles Anywhere sessions of the seal assume first."
  value       = one(aws_iam_role.rolesanywhere_sops_seal[*].arn)
}
