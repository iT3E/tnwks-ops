## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## Supplied by the calling environment.
## ---------------------------------------------------------------------------------------------------------------------

variable "default_retention_days" {
  description = "Days that S3 locks each new object version, in compliance mode. A change updates the bucket in place and holds for new versions only: a version keeps the lock that it got."
  type        = number
  nullable    = false

  validation {
    condition     = var.default_retention_days >= 1 && var.default_retention_days <= var.lock_cap_days && floor(var.default_retention_days) == var.default_retention_days
    error_message = "default_retention_days must be a whole number from 1 to lock_cap_days."
  }
}

variable "lock_cap_days" {
  description = "The most days of lock that a request may ask for. The bucket policy refuses more."
  type        = number
  nullable    = false
}

variable "expiration_days" {
  description = "Days after which the lifecycle removes a copy. More than lock_cap_days, so that no rule meets a version that is still locked."
  type        = number
  nullable    = false

  validation {
    condition     = var.expiration_days > var.lock_cap_days
    error_message = "expiration_days must be more than lock_cap_days."
  }
}

variable "admin_permission_set_name" {
  description = "Identity Center permission set whose role in this account may change the bucket, next to the root user."
  type        = string
}

variable "job_role_name" {
  description = "Name of the role of the copy job, which can add and list only. The role need not exist yet."
  type        = string
}

variable "ci_role_name" {
  description = "Name of the role in this account that a CI plan reads the settings with. The plan stops if the policy would let it change the bucket."
  type        = string
}

variable "read_only_session" {
  description = "true in a CI plan. When false, the plan stops unless the login of the run is a principal that the bucket policy lets through."
  type        = bool
  nullable    = false
}
