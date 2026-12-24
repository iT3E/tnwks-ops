## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## Values the calling environment must supply. Secrets are read from SOPS in
## the environment root and passed in, so this module stays free of any
## assumption about where secrets live on disk.
## ---------------------------------------------------------------------------------------------------------------------

variable "admin_email" {
  description = "Email address for the seeded Cognito admin user"
  type        = string
  sensitive   = true
}

variable "viewer_email" {
  description = "Email address for the seeded Cognito viewer user"
  type        = string
  sensitive   = true
}

variable "kiosk_email" {
  description = "Email address (username) for the shared kiosk identity: the kitchen wall display, signed in as a read-only viewer"
  type        = string
  sensitive   = true
}

variable "ses_domain" {
  description = "Domain to verify as an SES sending identity"
  type        = string
}

variable "rolesanywhere_ca_pem" {
  description = "PEM certificate of the CA trusted by IAM Roles Anywhere (public). Null disables Roles Anywhere."
  type        = string
  default     = null
}

variable "rolesanywhere_sops_common_names" {
  description = "Certificate CNs allowed to get a SOPS session through Roles Anywhere."
  type        = list(string)
  default     = []
}

variable "sops_role_arn" {
  description = "ARN of the management account's iam-role-sops, the only role the Roles Anywhere role may assume."
  type        = string
  default     = null
}

variable "rolesanywhere_seal" {
  description = <<-EOT
    The Roles Anywhere role of the seal (rolesanywhere_seal.tf), or null for none: the certificate CNs allowed a
    session, and the ARN of iam-role-sops-seal in the management account, the only role that it may assume.
  EOT
  type = object({
    common_names  = list(string)
    seal_role_arn = string
  })
  default = null

  validation {
    condition     = var.rolesanywhere_seal == null || try(length(var.rolesanywhere_seal.common_names) > 0, false)
    error_message = "rolesanywhere_seal.common_names must hold at least one CN."
  }
}

variable "rolesanywhere_backups_sites" {
  description = <<-EOT
    Backup roles for other sites (rolesanywhere.tf), keyed by site (wsl-02): the certificate CNs allowed a session,
    and the bucket key patterns that site may write and delete (it can read everything).
  EOT
  type = map(object({
    common_names   = list(string)
    write_prefixes = list(string)
  }))
  default = {}
}

variable "rolesanywhere_backups_prefixed" {
  description = <<-EOT
    Backup roles kept to their own prefixes of the bucket (rolesanywhere.tf), keyed by name (agents): the certificate
    CNs allowed a session, and the prefix (ending in /) that the role may list, read, write and delete.
    extra_prefixes gives the same role more prefixes of the same kind, for a second store of the same trust domain
    (agents-infra: cnpg-infra/, the CloudNativePG archive of its gateway). The role reaches nothing else in the
    bucket. With exclusive = true, a bucket policy (s3_backups.tf) also denies each of its prefixes to every other
    principal but backups_break_glass_role_arn_patterns. With allow_head_bucket = true, the role may also list the
    bucket with no prefix (HeadBucket, which barman-cloud calls before each archive and backup): it then sees the key
    names, not the data, across the bucket.
  EOT
  type = map(object({
    common_names      = list(string)
    prefix            = string
    extra_prefixes    = optional(list(string), [])
    exclusive         = optional(bool, false)
    allow_head_bucket = optional(bool, false)
  }))
  default = {}
  validation {
    condition = alltrue(flatten([
      for v in values(var.rolesanywhere_backups_prefixed) : [
        for p in concat([v.prefix], v.extra_prefixes) : endswith(p, "/") && length(p) > 1
      ]
    ]))
    error_message = "Each prefix and extra prefix must end in / and not be the bucket root."
  }
  # The list deny of an exclusive prefix (s3_backups.tf) matches the prefix
  # without its final / and anything after it, so it would also refuse a list
  # of another role whose prefix starts with that name. The check takes each
  # prefix and extra prefix of each entry, and no prefix may be on two
  # entries. It sees only the entries of this variable: not the prefixes that
  # the shared backup role or the site roles write (rolesanywhere_backups_sites,
  # kopiur/, cnpg/). Compare a new exclusive prefix with those by hand
  # (observability/tests/test_agent_repositories.py checks kopiur/ and cnpg/).
  validation {
    condition = alltrue(flatten([
      for a in flatten([for v in values(var.rolesanywhere_backups_prefixed) : concat([v.prefix], v.extra_prefixes)]) : [
        for b in flatten([for v in values(var.rolesanywhere_backups_prefixed) : concat([v.prefix], v.extra_prefixes)]) :
        a == b || !startswith(b, trimsuffix(a, "/"))
      ]
    ]))
    error_message = "No prefix may start with another prefix without its final /."
  }
  validation {
    condition = (
      length(flatten([for v in values(var.rolesanywhere_backups_prefixed) : concat([v.prefix], v.extra_prefixes)])) ==
      length(distinct(flatten([for v in values(var.rolesanywhere_backups_prefixed) : concat([v.prefix], v.extra_prefixes)])))
    )
    error_message = "A prefix may be on one entry only, once."
  }
}

variable "backups_break_glass_role_arn_patterns" {
  description = <<-EOT
    IAM role ARNs (ArnLike patterns) that keep access to an exclusive prefix of rolesanywhere_backups_prefixed next to
    its own role: the owner's way in for a restore by hand or a delete. An exclusive prefix needs at least one.
  EOT
  type        = list(string)
  default     = []
}

variable "rolesanywhere_backups_common_names" {
  description = "Certificate CNs allowed a Roles Anywhere session as the homelab backup role (S3 read/write on the backup bucket)."
  type        = list(string)
  default     = []
}
