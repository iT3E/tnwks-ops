## ---------------------------------------------------------------------------------------------------------------------
## FILES
## Files Terraform owns in a repository, from each repository's files map
## (path => content), committed to the default branch. An edit made on GitHub
## is drift, and the next apply puts the entry's content back.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  files = merge([
    for repo, cfg in var.repositories : {
      for path, content in cfg.files : "${repo}/${path}" => { repository = repo, path = path, content = content }
    }
  ]...)
}

resource "github_repository_file" "this" {
  for_each = local.files

  repository          = github_repository.this[each.value.repository].name
  file                = each.value.path
  content             = each.value.content
  commit_message      = "Update ${each.value.path} (Terraform)"
  overwrite_on_create = false
}
