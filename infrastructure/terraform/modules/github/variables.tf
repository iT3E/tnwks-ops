## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## ---------------------------------------------------------------------------------------------------------------------

variable "repositories" {
  description = <<-EOT
    Repositories of the account, by name. The settings default to what GitHub
    gives a new repository, so an entry lists only where a repository differs.
    The optional parts (vulnerability_alerts, actions, workflow_permissions,
    variables, environments, webhooks, rulesets) are only managed where they are set:
    null or empty leaves them alone. security_and_analysis and rulesets need a
    public repository on this account's plan. name defaults to the key; set it
    (from SOPS) where the real name must stay out of the code, under a
    neutral key: keys are state addresses and show in CI output.
  EOT
  type = map(object({
    name         = optional(string)
    visibility   = string
    description  = optional(string, "")
    homepage_url = optional(string, "")
    topics       = optional(list(string), [])

    has_issues      = optional(bool, true)
    has_wiki        = optional(bool, true)
    has_projects    = optional(bool, true)
    has_discussions = optional(bool, false)
    is_template     = optional(bool, false)
    archived        = optional(bool, false)

    # Create the repository with a first commit (a README). Used only when
    # the repository is created; null on the imported ones.
    auto_init = optional(bool)

    allow_merge_commit          = optional(bool, true)
    allow_squash_merge          = optional(bool, true)
    allow_rebase_merge          = optional(bool, true)
    allow_auto_merge            = optional(bool, false)
    allow_update_branch         = optional(bool, false)
    delete_branch_on_merge      = optional(bool, true) # account standard; GitHub's own default is false
    web_commit_signoff_required = optional(bool, false)
    squash_merge_commit_title   = optional(string, "COMMIT_OR_PR_TITLE")
    squash_merge_commit_message = optional(string, "COMMIT_MESSAGES")
    merge_commit_title          = optional(string, "MERGE_MESSAGE")
    merge_commit_message        = optional(string, "PR_TITLE")

    # "enabled" or "disabled" each. Public repositories only. The provider
    # reads back only these two, so the other secret scanning settings stay
    # unmanaged.
    security_and_analysis = optional(object({
      secret_scanning                 = string
      secret_scanning_push_protection = string
    }))

    # Dependabot alerts (github_repository_vulnerability_alerts).
    vulnerability_alerts = optional(bool)

    # Settings > Actions > General: whether Actions run, and which actions.
    actions = optional(object({
      enabled              = bool
      allowed_actions      = string
      sha_pinning_required = optional(bool, false)
    }))

    # Settings > Actions > General > Workflow permissions (GITHUB_TOKEN).
    workflow_permissions = optional(object({
      default_workflow_permissions     = string
      can_approve_pull_request_reviews = bool
    }))

    # Actions variables by name. Values are public: never a secret.
    variables = optional(map(string), {})

    # Deployment environments by name. reviewer_users are numeric user IDs.
    # branch_patterns and tag_patterns need
    # deployment_branch_policy.custom_branch_policies.
    # variables are the environment's Actions variables by name: never a
    # secret, but the root may pass values from SOPS that stay out of the code.
    environments = optional(map(object({
      can_admins_bypass   = optional(bool, true)
      prevent_self_review = optional(bool, false)
      wait_timer          = optional(number, 0)
      reviewer_users      = optional(list(number), [])
      deployment_branch_policy = optional(object({
        protected_branches     = bool
        custom_branch_policies = bool
      }))
      branch_patterns = optional(list(string), [])
      tag_patterns    = optional(list(string), [])
      variables       = optional(map(string), {})
    })), {})

    # The privacy standard of a public repository (design 0010 in tnwks-coe,
    # OQ-003), set by one flag rather than entries of environments and
    # rulesets. privacy_environment adds the environment privacy: it deploys
    # only from main and v* tags, so only a job of main or of a v* tag can
    # read the PRIVACY_TERMS it holds (set by task privacy:sync, never here).
    # privacy_release_tags adds the tag ruleset release-tags: only the
    # release GitHub App (var.release_app_id) creates, moves or deletes a v*
    # tag, admins included. It needs the App installed on the repository,
    # or the apply fails (422). Their keys are privacy and release-tags, the
    # same as an entry's own maps would give, so an entry that moves to a
    # flag keeps its state addresses and sets neither key itself.
    privacy_environment  = optional(bool, false)
    privacy_release_tags = optional(bool, false)

    # Files Terraform owns in the repository, path => content, committed to
    # the default branch (files.tf). On a repository with a ruleset the
    # commit goes past it as the owner (admin bypass).
    files = optional(map(string), {})

    # Repository webhooks by a key of our own (GitHub gives them no name).
    # No secret, and never updated: a webhook is created with these settings
    # or imported, and a change after that is made on GitHub (webhooks.tf).
    webhooks = optional(map(object({
      url          = string
      events       = list(string)
      content_type = optional(string, "form")
      insecure_ssl = optional(bool, false)
      active       = optional(bool, true)
    })), {})

    # Rulesets by name: of branches, or of tags with target = "tag".
    # bypass_actors: RepositoryRole 5 is admin,
    # Integration is a GitHub App ID.
    rulesets = optional(map(object({
      target      = optional(string, "branch")
      enforcement = optional(string, "active")
      include     = list(string)
      exclude     = optional(list(string), [])
      bypass_actors = optional(list(object({
        actor_type  = string
        actor_id    = optional(number)
        bypass_mode = optional(string, "always")
      })), [])

      creation                = optional(bool, false)
      update                  = optional(bool, false)
      deletion                = optional(bool, false)
      non_fast_forward        = optional(bool, false)
      required_linear_history = optional(bool, false)
      required_signatures     = optional(bool, false)

      pull_request = optional(object({
        allowed_merge_methods             = optional(list(string), ["merge", "squash", "rebase"])
        required_approving_review_count   = optional(number, 0)
        dismiss_stale_reviews_on_push     = optional(bool, false)
        require_code_owner_review         = optional(bool, false)
        require_last_push_approval        = optional(bool, false)
        required_review_thread_resolution = optional(bool, false)
      }))

      # Check context => GitHub App ID it must come from (null: any source).
      required_status_checks = optional(object({
        checks                               = map(number)
        strict_required_status_checks_policy = optional(bool, false)
        do_not_enforce_on_create             = optional(bool, false)
      }))
    })), {})
  }))

  validation {
    condition = alltrue([
      for name, repo in var.repositories :
      repo.visibility == "public" || (repo.security_and_analysis == null && length(repo.rulesets) == 0)
    ])
    error_message = "security_and_analysis and rulesets need a public repository: on this account's plan the API refuses them for private ones."
  }

  validation {
    condition = alltrue([
      for name, repo in var.repositories :
      repo.visibility == "public" || !(repo.privacy_environment || repo.privacy_release_tags)
    ])
    error_message = "privacy_environment and privacy_release_tags need a public repository."
  }

  validation {
    condition = alltrue([
      for name, repo in var.repositories : repo.privacy_environment || !repo.privacy_release_tags
    ])
    error_message = "privacy_release_tags needs privacy_environment: a v* tag deploys to the environment privacy."
  }

  validation {
    condition = alltrue([
      for name, repo in var.repositories : !(repo.privacy_environment && contains(keys(repo.environments), "privacy"))
    ])
    error_message = "An entry with privacy_environment has no environment privacy of its own: the flag adds it."
  }

  validation {
    condition = alltrue([
      for name, repo in var.repositories : !(repo.privacy_release_tags && contains(keys(repo.rulesets), "release-tags"))
    ])
    error_message = "An entry with privacy_release_tags has no ruleset release-tags of its own: the flag adds it."
  }
}

variable "release_app_id" {
  description = "App ID of the release GitHub App: the one actor that creates, moves or deletes a v* tag of an entry with privacy_release_tags (rulesets.tf)."
  type        = number
  default     = null

  validation {
    condition     = var.release_app_id != null || alltrue([for name, repo in var.repositories : !repo.privacy_release_tags])
    error_message = "privacy_release_tags needs release_app_id."
  }
}
