## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## ---------------------------------------------------------------------------------------------------------------------

output "bucket_name" {
  description = "The state bucket (C1)."
  value       = module.state.bucket_name
}

output "region" {
  description = "The region of the state bucket (C1)."
  value       = module.state.region
}

output "state_keys" {
  description = "The key of each root (C1)."
  value       = module.state.state_keys
}

output "ci_role_arns" {
  description = "The ARN of each CI role (C2), by <root>:<plan|apply>."
  value       = module.state.ci_role_arns
}

output "trail_arn" {
  description = "The trail of the object reads and writes of the state bucket."
  value       = module.state.trail_arn
}

output "boundary_policy_arn" {
  description = "The permissions boundary of each CI role."
  value       = module.state.boundary_policy_arn
}
