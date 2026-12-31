## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## Re-exported from the module so workspace output names are unchanged.
## ---------------------------------------------------------------------------------------------------------------------

output "auth_acm_certificate_arn" {
  description = "ARN of the us-east-1 ACM cert for auth.tnwks.us. Consumed by aws_cognito_user_pool_domain in a follow-up apply."
  value       = module.aws.auth_acm_certificate_arn
}

output "auth_acm_validation_records" {
  description = "DNS validation CNAMEs to add in the cloudflare workspace so ACM can issue the cert."
  value       = module.aws.auth_acm_validation_records
}

output "cognito_agent_client_id" {
  description = "App client ID for the Ori agent."
  value       = module.aws.cognito_agent_client_id
}

output "cognito_agent_client_secret" {
  description = "App client secret for the Ori agent."
  value       = module.aws.cognito_agent_client_secret
  sensitive   = true
}

output "cognito_custom_domain_cloudfront_distribution" {
  description = "CloudFront distribution Cognito assigns to the custom domain. Consumed by the cloudflare workspace as the CNAME target for auth.tnwks.us."
  value       = module.aws.cognito_custom_domain_cloudfront_distribution
}

output "cognito_hosted_ui_domain" {
  description = "Fully-qualified hosted UI domain."
  value       = module.aws.cognito_hosted_ui_domain
}

output "cognito_immich_client_id" {
  description = "App client ID for Immich (built-in OAuth)."
  value       = module.aws.cognito_immich_client_id
}

output "cognito_immich_client_secret" {
  description = "App client secret for Immich. Copied into the immich Secret (SOPS) in kubernetes/apps/selfhosted/immich/app."
  value       = module.aws.cognito_immich_client_secret
  sensitive   = true
}

output "cognito_mealie_client_id" {
  description = "App client ID for Mealie (built-in OIDC)."
  value       = module.aws.cognito_mealie_client_id
}

output "cognito_mealie_client_secret" {
  description = "App client secret for Mealie. Copied into the mealie Secret (SOPS) in kubernetes/apps/production/mealie/app."
  value       = module.aws.cognito_mealie_client_secret
  sensitive   = true
}

output "cognito_oauth2_proxy_client_id" {
  description = "App client ID for oauth2-proxy."
  value       = module.aws.cognito_oauth2_proxy_client_id
}

output "cognito_oauth2_proxy_client_secret" {
  description = "App client secret for oauth2-proxy."
  value       = module.aws.cognito_oauth2_proxy_client_secret
  sensitive   = true
}

output "cognito_home_assistant_client_id" {
  description = "App client ID for Home Assistant (hass-oidc-auth). Public value — copied into kubernetes/apps/home-automation/home-assistant/app/helmrelease.yaml."
  value       = module.aws.cognito_home_assistant_client_id
}

output "cognito_onboard_client_id" {
  description = "App client ID for the static onboarding site (onboard.tnwks.us). Public value — copied into kubernetes/apps/auth/onboard/app/static/config.js."
  value       = module.aws.cognito_onboard_client_id
}

output "cognito_user_pool_arn" {
  description = "Cognito user pool ARN."
  value       = module.aws.cognito_user_pool_arn
}

output "cognito_user_pool_endpoint" {
  description = "OIDC issuer URL for oauth2-proxy."
  value       = module.aws.cognito_user_pool_endpoint
}

output "cognito_user_pool_id" {
  description = "Cognito user pool ID."
  value       = module.aws.cognito_user_pool_id
}

output "smtp_username" {
  value     = module.aws.smtp_username
  sensitive = true
}

output "smtp_password" {
  value     = module.aws.smtp_password
  sensitive = true
}

output "rolesanywhere_trust_anchor_arn" {
  description = "Roles Anywhere trust anchor ARN."
  value       = module.aws.rolesanywhere_trust_anchor_arn
}

output "rolesanywhere_sops_profile_arn" {
  description = "Roles Anywhere profile ARN for SOPS sessions."
  value       = module.aws.rolesanywhere_sops_profile_arn
}

output "rolesanywhere_sops_role_arn" {
  description = "Role that Roles Anywhere SOPS sessions assume."
  value       = module.aws.rolesanywhere_sops_role_arn
}

output "cognito_kiosk_temp_password" {
  description = "First-sign-in password for the kiosk user (Cognito makes it choose a new one and enroll MFA then)."
  value       = module.aws.cognito_kiosk_temp_password
  sensitive   = true
}

output "homelab_backups_bucket" {
  description = "S3 bucket for homelab-wsl backups (cnpg/, kopiur/)."
  value       = module.aws.homelab_backups_bucket
}

output "rolesanywhere_backups_profile_arn" {
  description = "Roles Anywhere profile for the homelab-wsl backup credential refresher."
  value       = module.aws.rolesanywhere_backups_profile_arn
}

output "rolesanywhere_backups_role_arn" {
  description = "Role the homelab-wsl backup tools assume through Roles Anywhere."
  value       = module.aws.rolesanywhere_backups_role_arn
}

output "rolesanywhere_backups_site_profile_arns" {
  description = "Roles Anywhere profile per backup site (wsl-02)."
  value       = module.aws.rolesanywhere_backups_site_profile_arns
}

output "rolesanywhere_backups_site_role_arns" {
  description = "Role per backup site, assumed through Roles Anywhere."
  value       = module.aws.rolesanywhere_backups_site_role_arns
}

output "rolesanywhere_backups_prefixed_profile_arns" {
  description = "Roles Anywhere profile per prefixed backup role (agents)."
  value       = module.aws.rolesanywhere_backups_prefixed_profile_arns
}

output "rolesanywhere_backups_prefixed_role_arns" {
  description = "Prefixed backup role per name, assumed through Roles Anywhere."
  value       = module.aws.rolesanywhere_backups_prefixed_role_arns
}

output "security_trail_bucket" {
  description = "S3 bucket of the organization trail."
  value       = module.security.trail_bucket
}

output "security_trail_arn" {
  description = "ARN of the organization trail."
  value       = module.security.trail_arn
}

output "rolesanywhere_security_audit_profile_arn" {
  description = "Roles Anywhere profile of the security audit role (RA_SECURITY_AUDIT_PROFILE_ARN on homelab-wsl-02)."
  value       = module.security.rolesanywhere_audit_profile_arn
}

output "rolesanywhere_security_audit_role_arn" {
  description = "The security audit role of the prod account, assumed through Roles Anywhere."
  value       = module.security.rolesanywhere_audit_role_arn
}

output "rolesanywhere_security_trail_profile_arn" {
  description = "Roles Anywhere profile of the trail reader role (RA_SECURITY_TRAIL_PROFILE_ARN on homelab-wsl-02)."
  value       = module.security.rolesanywhere_trail_profile_arn
}

output "rolesanywhere_security_trail_role_arn" {
  description = "The trail reader role, assumed through Roles Anywhere."
  value       = module.security.rolesanywhere_trail_role_arn
}

output "security_audit_management_role_arn" {
  description = "The security audit role of the management account, assumed from the audit role of the prod account."
  value       = module.security.audit_management_role_arn
}

output "photo_archive_bucket" {
  description = "The photo archive bucket (PHOTO_ARCHIVE_BUCKET on homelab-wsl-02)."
  value       = module.photo_archive.archive_bucket
}

output "photo_archive_inventory_bucket" {
  description = "The inventory bucket of the photo archive (PHOTO_ARCHIVE_INVENTORY_BUCKET on homelab-wsl-02)."
  value       = module.photo_archive.inventory_bucket
}

output "rolesanywhere_photo_archive_upload_profile_arn" {
  description = "Roles Anywhere profile of the photo archive upload role (RA_PHOTO_ARCHIVE_UPLOAD_PROFILE_ARN on homelab-wsl-02)."
  value       = module.photo_archive.upload_profile_arn
}

output "rolesanywhere_photo_archive_upload_role_arn" {
  description = "The photo archive upload role (RA_PHOTO_ARCHIVE_UPLOAD_ROLE_ARN on homelab-wsl-02)."
  value       = module.photo_archive.upload_role_arn
}

output "rolesanywhere_photo_archive_extend_profile_arn" {
  description = "Roles Anywhere profile of the photo archive extend role (RA_PHOTO_ARCHIVE_EXTEND_PROFILE_ARN on homelab-wsl-02)."
  value       = module.photo_archive.extend_profile_arn
}

output "rolesanywhere_photo_archive_extend_role_arn" {
  description = "The photo archive extend role (RA_PHOTO_ARCHIVE_EXTEND_ROLE_ARN on homelab-wsl-02)."
  value       = module.photo_archive.extend_role_arn
}

output "rolesanywhere_photo_archive_audit_profile_arn" {
  description = "Roles Anywhere profile of the photo archive audit role (RA_PHOTO_ARCHIVE_AUDIT_PROFILE_ARN on homelab-wsl-02)."
  value       = module.photo_archive.audit_profile_arn
}

output "rolesanywhere_photo_archive_audit_role_arn" {
  description = "The photo archive audit role (RA_PHOTO_ARCHIVE_AUDIT_ROLE_ARN on homelab-wsl-02)."
  value       = module.photo_archive.audit_role_arn
}

output "rolesanywhere_photo_archive_restore_profile_arn" {
  description = "Roles Anywhere profile of the photo archive restore role, for the owner's workstation only."
  value       = module.photo_archive.restore_profile_arn
}

output "rolesanywhere_photo_archive_restore_role_arn" {
  description = "The photo archive restore role, for the owner's workstation only."
  value       = module.photo_archive.restore_role_arn
}

output "rolesanywhere_sops_seal_profile_arn" {
  description = "Roles Anywhere profile ARN for sessions of the seal."
  value       = module.aws.rolesanywhere_sops_seal_profile_arn
}

output "rolesanywhere_sops_seal_role_arn" {
  description = "Role that Roles Anywhere sessions of the seal assume first."
  value       = module.aws.rolesanywhere_sops_seal_role_arn
}
