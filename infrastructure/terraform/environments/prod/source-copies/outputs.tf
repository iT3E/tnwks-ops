## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## The owner reads these in his plan, before the apply.
## ---------------------------------------------------------------------------------------------------------------------

output "bucket_name" {
  description = "The bucket for copies of outside sources."
  value       = module.source_copies.bucket_name
}

output "job_role_name" {
  description = "The name that the role of the copy job must have."
  value       = module.source_copies.job_role_name
}

output "default_retention_days" {
  description = "The default lock of a new object version, in days."
  value       = module.source_copies.default_retention_days
}

output "admin_role_arn" {
  description = "The SSO admin role that the plan found in the prod account."
  value       = module.source_copies.admin_role_arn
}

output "admin_role_stays_allowed" {
  description = "true: the bucket policy lets that role through."
  value       = module.source_copies.admin_role_stays_allowed
}

output "login_stays_allowed" {
  description = "true: the bucket policy lets the login of this run through. false in a CI plan."
  value       = module.source_copies.login_stays_allowed
}
