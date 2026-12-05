## ---------------------------------------------------------------------------------------------------------------------
## REPOSITORIES
## One github_repository per entry in var.repositories.
##
## Never deleted by Terraform: prevent_destroy refuses any plan that would,
## and archive_on_destroy archives instead of deleting should the guard ever
## be lifted. GitHub never reports archive_on_destroy, so it lives only in the
## state and an import can't fill it in: a repository imported later plans as
## an import plus an in-place update for it (docs/operations/github.md).
## No template, fork or source_* arguments: on an existing repository they
## force a replacement, which is a delete. The deprecated private,
## default_branch, vulnerability_alerts, pages and has_downloads arguments stay
## unset (visibility and github_repository_vulnerability_alerts replace two of
## them).
## ---------------------------------------------------------------------------------------------------------------------

resource "github_repository" "this" {
  for_each = var.repositories

  # The key, unless the entry names the repository (a neutral key whose real
  # name comes from SOPS in the root).
  name         = coalesce(each.value.name, each.key)
  description  = each.value.description
  homepage_url = each.value.homepage_url
  visibility   = each.value.visibility
  topics       = each.value.topics

  has_issues      = each.value.has_issues
  has_wiki        = each.value.has_wiki
  has_projects    = each.value.has_projects
  has_discussions = each.value.has_discussions
  is_template     = each.value.is_template
  archived        = each.value.archived

  # Only read when the repository is created; null leaves an existing one
  # as it is.
  auto_init = each.value.auto_init

  # Archive, never delete, if a destroy ever gets past prevent_destroy.
  archive_on_destroy = true

  allow_merge_commit          = each.value.allow_merge_commit
  allow_squash_merge          = each.value.allow_squash_merge
  allow_rebase_merge          = each.value.allow_rebase_merge
  allow_auto_merge            = each.value.allow_auto_merge
  allow_update_branch         = each.value.allow_update_branch
  delete_branch_on_merge      = each.value.delete_branch_on_merge
  web_commit_signoff_required = each.value.web_commit_signoff_required
  squash_merge_commit_title   = each.value.squash_merge_commit_title
  squash_merge_commit_message = each.value.squash_merge_commit_message
  merge_commit_title          = each.value.merge_commit_title
  merge_commit_message        = each.value.merge_commit_message

  dynamic "security_and_analysis" {
    for_each = each.value.security_and_analysis == null ? [] : [each.value.security_and_analysis]
    content {
      secret_scanning {
        status = security_and_analysis.value.secret_scanning
      }
      secret_scanning_push_protection {
        status = security_and_analysis.value.secret_scanning_push_protection
      }
    }
  }

  lifecycle {
    prevent_destroy = true

    # Deprecated and unused by the provider (it no longer reads alerts here),
    # never sent to or read from GitHub; its default would otherwise show as
    # a change on every imported repository.
    ignore_changes = [ignore_vulnerability_alerts_during_read]
  }
}
