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
    environments/. Each gets a plan role and an apply role. owner_applied
    marks a root that CI plans and only the owner applies, from his desktop:
    it gets a plan role and no apply role, so no CI job can write its key.
    chain_role_name
    names a role in an account of this organization that both roles may
    assume (prod/aws: its providers chain into the prod account). management
    lists the objects of this account that the root manages: the plan role
    reads them, and the apply role changes them. admin marks a root with the
    reach of an admin of this account (bootstrap/state, bootstrap/aws-identity):
    its apply role gets the denies of the permissions boundary in its own
    policy too, and may not change its own policies or boundary.
    apply_environments replaces the apply environment in the trust of the
    apply role. plan_statements go into both roles, apply_statements into
    the apply role only.
  EOT
  type = map(object({
    owner_applied      = optional(bool, false)
    chain_role_name    = optional(string)
    admin              = optional(bool, false)
    apply_environments = optional(list(string))
    management = optional(object({
      iam_role_names         = list(string)
      budget_names           = list(string)
      cloudtrail_trail_names = list(string)
    }))
    plan_statements = optional(list(object({
      sid       = string
      actions   = list(string)
      resources = list(string)
    })), [])
    apply_statements = optional(list(object({
      sid       = string
      actions   = list(string)
      resources = list(string)
    })), [])
  }))

  validation {
    condition = alltrue([
      for cfg in values(var.ci_roots) :
      !cfg.admin && cfg.apply_environments == null && length(cfg.apply_statements) == 0
      if cfg.owner_applied
    ])
    error_message = "A root with owner_applied has no apply role: it takes no admin, no apply_environments and no apply_statements."
  }
}

variable "hand_roots" {
  description = "The roots with no CI role at all, by path under environments/: CI neither plans nor applies them. Only the SSO admin role reads or writes their keys. A root that CI plans and the owner applies is a ci_roots entry with owner_applied. Since Design Doc v0.6 of effort 0018 each root is a CI root, so the list is empty."
  type        = list(string)
  default     = []
}

variable "state_root" {
  description = "The CI root that applies this module (bootstrap/state). Its apply role is the one role that may change the permissions boundary and the bucket settings."
  type        = string

  validation {
    condition     = contains(keys(var.ci_roots), var.state_root)
    error_message = "state_root must be a key of ci_roots."
  }

  validation {
    condition     = !try(var.ci_roots[var.state_root].owner_applied, false)
    error_message = "state_root needs its apply role, so it cannot be a root with owner_applied."
  }
}

variable "boundary_policy_name" {
  description = "Name of the permissions boundary that each CI role carries, and that each role made by a CI role must carry."
  type        = string
}

variable "bucket_policy_enabled" {
  description = "false holds the bucket policy back: the first apply of step 0 runs on local state with the temporary role, which no statement of the policy names. The state is copied into its key and read back, then a plan with true puts the policy on (task 1.6 of effort 0018)."
  type        = bool
  default     = true
  nullable    = false
}
