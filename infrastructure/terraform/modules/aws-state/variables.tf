## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## The calling root holds the values (environments/bootstrap/state).
## ---------------------------------------------------------------------------------------------------------------------

variable "bucket_name" {
  description = "Name of the state bucket. Neutral, with no account number, because each backend block names it."
  type        = string
}

variable "noncurrent_version_expiration_days" {
  description = "Days after a newer version until an old version of a key expires. Old versions keep old values, so this is also how long those stay."
  type        = number
}

variable "trail_name" {
  description = "Name of the trail that records each object read and write of the state bucket."
  type        = string
}

variable "trail_bucket_name" {
  description = "Name of the bucket that the trail writes its log files to."
  type        = string
}

variable "trail_log_expiration_days" {
  description = "Days after which a log file of the trail is deleted."
  type        = number
}

variable "github_repository" {
  description = "The repository whose workflows get the CI roles, as owner/name. Part of the subject in each trust."
  type        = string
}

variable "github_repository_id" {
  description = "Numeric ID of that repository. Each trust matches it next to the subject, so a new repository under the old name gets no role."
  type        = string
}

variable "apply_environment" {
  description = "GitHub environment of the apply jobs. Its deployment branch policy admits only protected branches, so its subject stands for main."
  type        = string
}

variable "role_name_prefix" {
  description = "Prefix of each CI role name: <prefix>-<root path with - for />-<plan|apply>."
  type        = string
}

variable "admin_permission_set_name" {
  description = "Identity Center permission set whose role in this account is the only principal that may change the bucket."
  type        = string
}

variable "ci_roots" {
  description = <<-EOT
    The roots that CI plans and applies, keyed by their path under
    environments/. Each gets a plan role and an apply role. chain_role_name
    names a role in an account of this organization that both roles may
    assume (prod/aws: its providers chain into the prod account). management
    lists the objects of this account that the root manages: the plan role
    reads them, and the apply role changes them.
  EOT
  type = map(object({
    chain_role_name = optional(string)
    management = optional(object({
      iam_role_names         = list(string)
      budget_names           = list(string)
      cloudtrail_trail_names = list(string)
    }))
  }))
}

variable "hand_roots" {
  description = "The roots that only the owner applies, by path under environments/. Only the SSO admin role reads or writes their keys."
  type        = list(string)
}
