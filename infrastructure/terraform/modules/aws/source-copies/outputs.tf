## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## For the runbook (docs/operations/source-copies.md) and for the role of the copy job.
## ---------------------------------------------------------------------------------------------------------------------

output "bucket_name" {
  description = "The bucket for copies of outside sources."
  value       = aws_s3_bucket.copies.id
}

output "job_role_name" {
  description = "The name that the role of the copy job must have: the bucket policy matches it."
  value       = var.job_role_name
}

output "default_retention_days" {
  description = "The default lock of a new object version, in days."
  value       = var.default_retention_days
}

output "admin_role_arn" {
  description = "The SSO admin role that the plan found in the account."
  value       = one(local.admin_role_arns)
}

output "admin_role_stays_allowed" {
  description = "true: the account has one SSO admin role, and the bucket policy lets it through."
  value       = local.admin_role_stays_allowed
}

output "login_stays_allowed" {
  description = "true: the bucket policy lets the login of this run through. false in a CI plan."
  value       = local.login_stays_allowed
}
