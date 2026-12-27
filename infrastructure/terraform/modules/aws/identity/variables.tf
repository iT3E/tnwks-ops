## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## Supplied by the calling environment.
## ---------------------------------------------------------------------------------------------------------------------

variable "ci_trail_read" {
  description = <<-EOT
    The CI roles of bootstrap/state that get s3:ListBucket on its trail bucket
    (ci_trail_read.tf), or null for none. Their own policy lists only the
    state bucket, and they cannot change it.
  EOT
  type = object({
    role_names        = set(string)
    trail_bucket_name = string
  })
  default = null
}

variable "seal_role" {
  description = <<-EOT
    The role that encrypts new SOPS files (seal_role.tf). trusted_role_name is
    the one role of the prod account that may assume it. boundary_policy_name
    is the permissions boundary that bootstrap/state makes.
  EOT
  type = object({
    name                 = string
    trusted_role_name    = string
    boundary_policy_name = string
  })
}

variable "step0_role" {
  description = <<-EOT
    The temporary role of step 0 of effort 0018 (step0_role.tf), or null for
    none. environment is the one GitHub environment that its trust admits.
    expires_at (RFC 3339) ends its trust. The bucket, trail, prefix and
    boundary names are those of bootstrap/state: its policy reaches only
    those objects.
  EOT
  type = object({
    name                 = string
    environment          = string
    expires_at           = string
    github_repository    = string
    github_repository_id = string
    state_bucket_name    = string
    trail_bucket_name    = string
    trail_name           = string
    ci_role_name_prefix  = string
    boundary_policy_name = string
  })
  default = null

  validation {
    condition     = var.step0_role == null || can(formatdate("YYYY", var.step0_role.expires_at))
    error_message = "step0_role.expires_at must be a time in RFC 3339 format."
  }
}
