## ---------------------------------------------------------------------------------------------------------------------
## ENVIRONMENTS
## Deployment environments, their branch and tag policies and their Actions variables,
## from each repository's environments map and privacy_environment flag. Environment secrets are not
## managed here.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  # The environment privacy of an entry with privacy_environment
  # (variables.tf): main and v* tags only. Under the key privacy, as an
  # entry's own environment, so the address and the PRIVACY_TERMS the
  # environment holds stay when an entry moves to the flag.
  privacy_environment = {
    can_admins_bypass   = true
    prevent_self_review = false
    wait_timer          = 0
    reviewer_users      = []
    deployment_branch_policy = {
      protected_branches     = false
      custom_branch_policies = true
    }
    branch_patterns = ["main"]
    tag_patterns    = ["v*"]
    variables       = {}
  }

  privacy_environments = {
    for repo, cfg in var.repositories : repo => {
      for name, env in { privacy = local.privacy_environment } : name => env if cfg.privacy_environment
    }
  }

  environments = merge([
    for repo, cfg in var.repositories : {
      for name, env in merge(cfg.environments, local.privacy_environments[repo]) : "${repo}/${name}" => merge(env, { repository = repo, environment = name })
    }
  ]...)

  # One policy per branch pattern of an environment.
  environment_branch_policies = merge([
    for key, env in local.environments : {
      for pattern in env.branch_patterns : "${key}/${pattern}" => {
        environment_key = key
        branch_pattern  = pattern
      }
    }
  ]...)

  # One policy per tag pattern of an environment.
  environment_tag_policies = merge([
    for key, env in local.environments : {
      for pattern in env.tag_patterns : "${key}/${pattern}" => {
        environment_key = key
        tag_pattern     = pattern
      }
    }
  ]...)

  # One variable per name of an environment's variables.
  environment_variables = merge([
    for key, env in local.environments : {
      for name, value in env.variables : "${key}/${name}" => {
        environment_key = key
        name            = name
        value           = value
      }
    }
  ]...)
}

resource "github_repository_environment" "this" {
  for_each = local.environments

  repository          = github_repository.this[each.value.repository].name
  environment         = each.value.environment
  can_admins_bypass   = each.value.can_admins_bypass
  prevent_self_review = each.value.prevent_self_review
  wait_timer          = each.value.wait_timer

  dynamic "reviewers" {
    for_each = length(each.value.reviewer_users) == 0 ? [] : [each.value.reviewer_users]
    content {
      users = reviewers.value
    }
  }

  dynamic "deployment_branch_policy" {
    for_each = each.value.deployment_branch_policy == null ? [] : [each.value.deployment_branch_policy]
    content {
      protected_branches     = deployment_branch_policy.value.protected_branches
      custom_branch_policies = deployment_branch_policy.value.custom_branch_policies
    }
  }
}

resource "github_repository_environment_deployment_policy" "this" {
  for_each = local.environment_branch_policies

  repository     = github_repository_environment.this[each.value.environment_key].repository
  environment    = github_repository_environment.this[each.value.environment_key].environment
  branch_pattern = each.value.branch_pattern
}

resource "github_repository_environment_deployment_policy" "tag" {
  for_each = local.environment_tag_policies

  repository  = github_repository_environment.this[each.value.environment_key].repository
  environment = github_repository_environment.this[each.value.environment_key].environment
  tag_pattern = each.value.tag_pattern
}

resource "github_actions_environment_variable" "this" {
  for_each = local.environment_variables

  repository    = github_repository_environment.this[each.value.environment_key].repository
  environment   = github_repository_environment.this[each.value.environment_key].environment
  variable_name = each.value.name
  value         = each.value.value
}
