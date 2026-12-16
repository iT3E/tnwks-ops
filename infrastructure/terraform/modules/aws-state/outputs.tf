## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## ---------------------------------------------------------------------------------------------------------------------

output "bucket_name" {
  description = "The state bucket. Each backend block names it (C1)."
  value       = aws_s3_bucket.state.id
}

output "region" {
  description = "The region of the state bucket. Each backend block names it (C1)."
  value       = local.region
}

output "state_keys" {
  description = "The key of each root (C1)."
  value       = local.state_keys
}

output "ci_role_arns" {
  description = "The ARN of each CI role (C2), by <root>:<plan|apply>."
  value       = { for key, role in aws_iam_role.ci : key => role.arn }
}

output "trail_arn" {
  description = "The trail of the object reads and writes of the state bucket."
  value       = aws_cloudtrail.state.arn
}

output "boundary_policy_arn" {
  description = "The permissions boundary of each CI role."
  value       = aws_iam_policy.boundary.arn
}
