## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## Re-exported by the calling environment. The bucket names and the upload, extend and audit ARNs go to the cluster
## settings of homelab-wsl-02 (PHOTO_ARCHIVE_* and RA_PHOTO_ARCHIVE_*). The restore ARNs go to the owner's workstation.
## A role with an empty CN list has null outputs.
## ---------------------------------------------------------------------------------------------------------------------

output "archive_bucket" {
  description = "The archive bucket (PHOTO_ARCHIVE_BUCKET)."
  value       = aws_s3_bucket.archive.bucket
}

output "inventory_bucket" {
  description = "The inventory bucket: S3 Inventory and the done records (PHOTO_ARCHIVE_INVENTORY_BUCKET)."
  value       = aws_s3_bucket.inventory.bucket
}

output "upload_profile_arn" {
  description = "Roles Anywhere profile of the upload role (RA_PHOTO_ARCHIVE_UPLOAD_PROFILE_ARN)."
  value       = try(aws_rolesanywhere_profile.rolesanywhere["upload"].arn, null)
}

output "upload_role_arn" {
  description = "The upload role (RA_PHOTO_ARCHIVE_UPLOAD_ROLE_ARN)."
  value       = try(aws_iam_role.rolesanywhere["upload"].arn, null)
}

output "extend_profile_arn" {
  description = "Roles Anywhere profile of the extend role (RA_PHOTO_ARCHIVE_EXTEND_PROFILE_ARN)."
  value       = try(aws_rolesanywhere_profile.rolesanywhere["extend"].arn, null)
}

output "extend_role_arn" {
  description = "The extend role (RA_PHOTO_ARCHIVE_EXTEND_ROLE_ARN)."
  value       = try(aws_iam_role.rolesanywhere["extend"].arn, null)
}

output "audit_profile_arn" {
  description = "Roles Anywhere profile of the audit role (RA_PHOTO_ARCHIVE_AUDIT_PROFILE_ARN)."
  value       = try(aws_rolesanywhere_profile.rolesanywhere["audit"].arn, null)
}

output "audit_role_arn" {
  description = "The audit role (RA_PHOTO_ARCHIVE_AUDIT_ROLE_ARN)."
  value       = try(aws_iam_role.rolesanywhere["audit"].arn, null)
}

output "restore_profile_arn" {
  description = "Roles Anywhere profile of the restore role, for the owner's workstation. Never in a cluster setting."
  value       = try(aws_rolesanywhere_profile.rolesanywhere["restore"].arn, null)
}

output "restore_role_arn" {
  description = "The restore role, for the owner's workstation. Never in a cluster setting."
  value       = try(aws_iam_role.rolesanywhere["restore"].arn, null)
}
