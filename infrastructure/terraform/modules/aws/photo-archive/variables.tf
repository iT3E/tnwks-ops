## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## Supplied by the calling environment.
## ---------------------------------------------------------------------------------------------------------------------

variable "rolesanywhere_trust_anchor_arn" {
  description = "ARN of the IAM Roles Anywhere trust anchor (modules/aws/rolesanywhere.tf) that the four archive roles trust."
  type        = string
}

variable "rolesanywhere_upload_common_names" {
  description = "Certificate CNs allowed a Roles Anywhere session as the upload role (put objects under the archive prefixes, put done records). Empty removes the role."
  type        = list(string)
  default     = []
}

variable "rolesanywhere_extend_common_names" {
  description = "Certificate CNs allowed a Roles Anywhere session as the extend role (list object versions, set their retention). Empty removes the role."
  type        = list(string)
  default     = []
}

variable "rolesanywhere_audit_common_names" {
  description = "Certificate CNs allowed a Roles Anywhere session as the audit role (read the inventory bucket). Empty removes the role."
  type        = list(string)
  default     = []
}

variable "rolesanywhere_restore_common_names" {
  description = "Certificate CNs allowed a Roles Anywhere session as the restore role (restore and read archive objects). Its certificate never goes to a cluster. Empty removes the role."
  type        = list(string)
  default     = []
}

# The one-way door of the ramp (README, "The ramp"). Null: no default
# retention, so an object is locked only if a request locks it. A number: each
# new object version gets that many days of Compliance retention, which nobody
# can shorten or remove. The mode is always COMPLIANCE.
variable "default_retention_days" {
  description = "Default retention of the archive bucket, in days, in COMPLIANCE mode. Null for no default. At most 365, below the cap of the bucket policy."
  type        = number
  default     = null

  validation {
    condition = (
      var.default_retention_days == null ? true :
      var.default_retention_days >= 1 && var.default_retention_days <= 365 && floor(var.default_retention_days) == var.default_retention_days
    )
    error_message = "default_retention_days must be null or a whole number of days from 1 to 365 (the mode is always COMPLIANCE)."
  }
}

# The pilot of phase 2. While true, the upload role may write pilot/ and the
# extend role may set retention under it (the test of the cap). False takes
# pilot/ from both, at M3 with the default retention.
variable "pilot_open" {
  description = "While true, the upload role may write pilot/ and the extend role may set retention on it. Set false with the default retention (M3)."
  type        = bool
  default     = true
}
