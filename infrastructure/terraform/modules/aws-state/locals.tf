## ---------------------------------------------------------------------------------------------------------------------
## LOCALS
## The keys and role names that the other roots and the CI workflow depend on: contracts
## C1 and C2 of the execution plan of effort 0018 (tnwks-coe).
## ---------------------------------------------------------------------------------------------------------------------

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region

  # The SSO admin role of this account, by the name pattern that prod/aws
  # gives the SOPS trust. It also matches the pattern of the KMS key policy
  # (modules/aws/identity), and a new suffix of the role still matches.
  admin_role_pattern = "arn:aws:iam::${local.account_id}:role/aws-reserved/sso.amazonaws.com/*AWSReservedSSO_${var.admin_permission_set_name}_*"

  # C1: the key of a root is its path under environments/, then
  # terraform.tfstate. The lock file sits beside it, with the suffix .tflock.
  state_keys = {
    for root in concat(keys(var.ci_roots), var.hand_roots) : root => "${root}/terraform.tfstate"
  }

  # C2: two roles for each CI root, named <prefix>-<root path with - for />-<kind>.
  roles = merge([
    for root, cfg in var.ci_roots : {
      for kind in ["plan", "apply"] : "${root}:${kind}" => {
        root            = root
        kind            = kind
        name            = "${var.role_name_prefix}-${replace(root, "/", "-")}-${kind}"
        chain_role_name = cfg.chain_role_name
        management      = cfg.management
      }
    }
  ]...)

  # The CI roles of each root, by key of local.roles. Empty for a root that
  # only the owner applies.
  root_roles = {
    for root in keys(local.state_keys) : root => [
      for key, role in local.roles : key if role.root == root
    ]
  }

  # The subjects of each kind. A plan runs for a pull request, and the drift
  # run plans main. An apply runs only in the apply environment.
  subjects = {
    plan = [
      "repo:${var.github_repository}:pull_request",
      "repo:${var.github_repository}:ref:refs/heads/main",
    ]
    apply = [
      "repo:${var.github_repository}:environment:${var.apply_environment}",
    ]
  }

  # Built here and not read from the trail: the bucket policy of the trail
  # names it, and the trail needs that policy before it can be made.
  trail_arn = "arn:aws:cloudtrail:${local.region}:${local.account_id}:trail/${var.trail_name}"
}
