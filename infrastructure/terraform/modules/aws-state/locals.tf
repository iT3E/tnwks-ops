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
  # A root with owner_applied has the plan role only.
  roles = merge([
    for root, cfg in var.ci_roots : {
      for kind in concat(["plan"], cfg.owner_applied ? [] : ["apply"]) : "${root}:${kind}" => {
        root               = root
        kind               = kind
        name               = "${var.role_name_prefix}-${replace(root, "/", "-")}-${kind}"
        arn                = "arn:aws:iam::${local.account_id}:role/${var.role_name_prefix}-${replace(root, "/", "-")}-${kind}"
        chain_role_name    = cfg.chain_role_name
        management         = cfg.management
        admin              = cfg.admin
        state_root         = root == var.state_root
        apply_environments = cfg.apply_environments != null ? cfg.apply_environments : [var.apply_environment]
        plan_statements    = cfg.plan_statements
        apply_statements   = cfg.apply_statements
      }
    }
  ]...)

  # The CI roles of each root, by key of local.roles. Empty for a root of
  # hand_roots, and the plan role alone for a root with owner_applied.
  root_roles = {
    for root in keys(local.state_keys) : root => [
      for key, role in local.roles : key if role.root == root
    ]
  }

  # The subjects of each role. A plan runs for a pull request, and the drift
  # run plans main. A root with the reach of an admin plans only on main, in
  # the state-move workflow, never for a pull request. The check job of
  # state-move.yaml runs in the environment state-move (#3131), which deploys
  # from main only, so every plan role trusts that environment too. An apply
  # runs only in the environments of its root: the apply environment, or
  # state-admin for a root with the reach of an admin (Design Doc 4.1.13 of
  # effort 0018).
  plan_subjects = [
    "repo:${var.github_repository}:pull_request",
    "repo:${var.github_repository}:ref:refs/heads/main",
    "repo:${var.github_repository}:environment:state-move",
  ]
  admin_plan_subjects = [
    "repo:${var.github_repository}:ref:refs/heads/main",
    "repo:${var.github_repository}:environment:state-move",
  ]
  role_subjects = {
    for key, role in local.roles : key => role.kind == "plan" ? tolist(role.admin ? local.admin_plan_subjects : local.plan_subjects) : [for env in role.apply_environments : "repo:${var.github_repository}:environment:${env}"]
  }

  # The permissions boundary (iam_boundary.tf), the CI roles, and the apply
  # role of the state root: the one role that may change the boundary and the
  # bucket settings (Q14 a). Built from names, so the boundary waits for no
  # role, and each role waits for the boundary.
  boundary_arn              = "arn:aws:iam::${local.account_id}:policy/${var.boundary_policy_name}"
  ci_role_arn_pattern       = "arn:aws:iam::${local.account_id}:role/${var.role_name_prefix}-*"
  state_root_apply_role_arn = "arn:aws:iam::${local.account_id}:role/${var.role_name_prefix}-${replace(var.state_root, "/", "-")}-apply"

  # Built here and not read from the trail: the bucket policy of the trail
  # names it, and the trail needs that policy before it can be made.
  trail_arn = "arn:aws:cloudtrail:${local.region}:${local.account_id}:trail/${var.trail_name}"
}
