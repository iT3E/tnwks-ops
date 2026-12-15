## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## Effort 0018 of the CoE: this root starts on an empty state key, so each
## object that modules/github manages imports with no action. Each import
## block uses for_each over the same map as its resource: the locals below
## rebuild the maps of modules/github, with the same keys, from
## local.github_repositories, the module's input (main.tf). The numeric IDs
## of the deployment policies, the rulesets and the webhooks come from
## read-only GETs of the GitHub API at plan time, so no ID is written here.
## Take this file out in a later PR, once an apply has imported everything
## (docs/operations/github.md).
## ---------------------------------------------------------------------------------------------------------------------

locals {
  # Repository key => repository name: the key, unless the entry names the
  # repository (a neutral key whose name comes from SOPS).
  import_names = {
    for key, repo in local.github_repositories : key => coalesce(try(repo.name, null), key)
  }

  # Keyed by repository, for the repositories that set them (actions.tf and
  # security.tf of modules/github).
  import_actions_permissions = {
    for key, repo in local.github_repositories : key => local.import_names[key] if try(repo.actions, null) != null
  }
  import_workflow_permissions = {
    for key, repo in local.github_repositories : key => local.import_names[key] if try(repo.workflow_permissions, null) != null
  }
  import_vulnerability_alerts = {
    for key, repo in local.github_repositories : key => local.import_names[key] if try(repo.vulnerability_alerts, null) != null
  }

  # Key => import ID. A file's ID ends in an empty branch: the default branch.
  import_actions_variables = merge([
    for key, repo in local.github_repositories : {
      for name, value in try(repo.variables, {}) : "${key}/${name}" => "${local.import_names[key]}:${name}"
    }
  ]...)
  import_files = merge([
    for key, repo in local.github_repositories : {
      for path, content in try(repo.files, {}) : "${key}/${path}" => "${local.import_names[key]}:${path}:"
    }
  ]...)
  import_environments = merge([
    for key, repo in local.github_repositories : {
      for env, cfg in try(repo.environments, {}) : "${key}/${env}" => "${local.import_names[key]}:${env}"
    }
  ]...)
  import_environment_variables = merge(flatten([
    for key, repo in local.github_repositories : [
      for env, cfg in try(repo.environments, {}) : {
        for name, value in try(cfg.variables, {}) : "${key}/${env}/${name}" => "${local.import_names[key]}:${env}:${name}"
      }
    ]
  ])...)

  # The numeric ID of these comes from the GitHub API (the data sources
  # below), matched by type and pattern, by name, or by the hash of the URL.
  import_branch_policies = merge(flatten([
    for key, repo in local.github_repositories : [
      for env, cfg in try(repo.environments, {}) : {
        for pattern in try(cfg.branch_patterns, []) : "${key}/${env}/${pattern}" => {
          environment_key = "${key}/${env}"
          prefix          = "${local.import_names[key]}:${env}"
          type            = "branch"
          pattern         = pattern
        }
      }
    ]
  ])...)
  import_tag_policies = merge(flatten([
    for key, repo in local.github_repositories : [
      for env, cfg in try(repo.environments, {}) : {
        for pattern in try(cfg.tag_patterns, []) : "${key}/${env}/${pattern}" => {
          environment_key = "${key}/${env}"
          prefix          = "${local.import_names[key]}:${env}"
          type            = "tag"
          pattern         = pattern
        }
      }
    ]
  ])...)
  import_rulesets = merge([
    for key, repo in local.github_repositories : {
      for name, ruleset in try(repo.rulesets, {}) : "${key}/${name}" => {
        repository_key = key
        name           = name
      }
    }
  ]...)
  # The hash keeps the URL, a SOPS value, out of the comparison.
  import_webhooks = merge([
    for key, repo in local.github_repositories : {
      for name, hook in try(repo.webhooks, {}) : "${key}/${name}" => {
        repository_key = key
        url_sha256     = nonsensitive(sha256(hook.url))
      }
    }
  ]...)

  # The endpoints of the read-only GETs.
  import_policy_endpoints = merge([
    for key, repo in local.github_repositories : {
      for env, cfg in try(repo.environments, {}) : "${key}/${env}" => "repos/iT3E/${local.import_names[key]}/environments/${env}/deployment-branch-policies"
      if length(try(cfg.branch_patterns, [])) + length(try(cfg.tag_patterns, [])) > 0
    }
  ]...)
  import_ruleset_endpoints = {
    for key, repo in local.github_repositories : key => "repos/iT3E/${local.import_names[key]}/rulesets" if length(try(repo.rulesets, {})) > 0
  }
  import_webhook_endpoints = {
    for key, repo in local.github_repositories : key => "repos/iT3E/${local.import_names[key]}/hooks" if length(try(repo.webhooks, {})) > 0
  }
}

data "github_rest_api" "deployment_policies" {
  for_each = local.import_policy_endpoints

  endpoint = each.value
}

data "github_rest_api" "rulesets" {
  for_each = local.import_ruleset_endpoints

  endpoint = each.value
}

data "github_rest_api" "webhooks" {
  for_each = local.import_webhook_endpoints

  endpoint = each.value
}

import {
  for_each = local.import_names

  to = module.github.github_repository.this[each.key]
  id = each.value
}

import {
  for_each = local.import_actions_permissions

  to = module.github.github_actions_repository_permissions.this[each.key]
  id = each.value
}

import {
  for_each = local.import_workflow_permissions

  to = module.github.github_workflow_repository_permissions.this[each.key]
  id = each.value
}

import {
  for_each = local.import_vulnerability_alerts

  to = module.github.github_repository_vulnerability_alerts.this[each.key]
  id = each.value
}

import {
  for_each = local.import_actions_variables

  to = module.github.github_actions_variable.this[each.key]
  id = each.value
}

import {
  for_each = local.import_files

  to = module.github.github_repository_file.this[each.key]
  id = each.value
}

import {
  for_each = local.import_environments

  to = module.github.github_repository_environment.this[each.key]
  id = each.value
}

import {
  for_each = local.import_environment_variables

  to = module.github.github_actions_environment_variable.this[each.key]
  id = each.value
}

import {
  for_each = local.import_branch_policies

  to = module.github.github_repository_environment_deployment_policy.this[each.key]
  id = "${each.value.prefix}:${one([for p in jsondecode(data.github_rest_api.deployment_policies[each.value.environment_key].body).branch_policies : p.id if try(p.type, "branch") == each.value.type && p.name == each.value.pattern])}"
}

import {
  for_each = local.import_tag_policies

  to = module.github.github_repository_environment_deployment_policy.tag[each.key]
  id = "${each.value.prefix}:${one([for p in jsondecode(data.github_rest_api.deployment_policies[each.value.environment_key].body).branch_policies : p.id if try(p.type, "branch") == each.value.type && p.name == each.value.pattern])}"
}

import {
  for_each = local.import_rulesets

  to = module.github.github_repository_ruleset.this[each.key]
  id = "${local.import_names[each.value.repository_key]}:${one([for r in jsondecode(data.github_rest_api.rulesets[each.value.repository_key].body) : r.id if r.name == each.value.name])}"
}

import {
  for_each = local.import_webhooks

  to = module.github.github_repository_webhook.this[each.key]
  id = "${local.import_names[each.value.repository_key]}/${one([for h in jsondecode(data.github_rest_api.webhooks[each.value.repository_key].body) : h.id if sha256(h.config.url) == each.value.url_sha256])}"
}
