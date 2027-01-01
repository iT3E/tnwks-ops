## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## The state bucket of each Terraform root, its policy, the CI roles of each root, their
## permissions boundary and the trail of the bucket. modules/aws-state holds the resources, this
## file the values.
## ---------------------------------------------------------------------------------------------------------------------

module "state" {
  source = "../../../modules/aws-state"

  bucket_name                        = "tnwks-ops-terraform-state"
  noncurrent_version_expiration_days = 90

  trail_name                = "tnwks-terraform-state-trail"
  trail_bucket_name         = "tnwks-ops-terraform-state-trail"
  trail_log_expiration_days = 90

  github_repository    = "iT3E/tnwks-ops"
  github_repository_id = "636416946"
  apply_environment    = "prod"

  role_name_prefix          = "tnwks-tf"
  admin_permission_set_name = "AdministratorAccess"

  # The boundary of each CI role, and the root whose apply role alone may
  # change it and the bucket settings (Design Doc 4.1.13, Q14 a).
  boundary_policy_name = "tnwks-tf-boundary"
  state_root           = "bootstrap/state"

  # The first apply of step 0 holds the policy back (README.md).
  bucket_policy_enabled = var.bucket_policy_enabled

  # The 8 roots that CI plans and applies, and prod/source-copies, which CI
  # only plans. prod/aws chains into the prod
  # account and manages objects of this account; the 5 network and SaaS roots
  # need AWS only for their state. The 2 bootstrap roots have the reach of an
  # admin of this account: their apply roles run only in the environments
  # named here, and state-move.yaml (not terraform.yaml) runs them.
  ci_roots = {
    # The SOPS key, the SOPS role, Identity Center and the prod account. Its
    # apply role trusts only state-admin.
    "bootstrap/aws-identity" = {
      admin              = true
      apply_environments = ["state-admin"]
      plan_statements = [
        {
          sid = "ReadTheIdentityObjects"
          actions = [
            "iam:Get*",
            "iam:List*",
            "identitystore:Describe*",
            "identitystore:Get*",
            "identitystore:List*",
            "kms:Describe*",
            "kms:Get*",
            "kms:List*",
            "organizations:Describe*",
            "organizations:List*",
            "sso:Describe*",
            "sso:Get*",
            "sso:List*",
          ]
          resources = ["*"]
        },
      ]
      apply_statements = [
        {
          sid       = "ChangeIdentityCenter"
          actions   = ["identitystore:*", "sso:*"]
          resources = ["*"]
        },
        {
          # The actions of the admin statement of the key policy, but the
          # delete and the disable, which the boundary denies.
          sid = "ChangeTheSopsKey"
          actions = [
            "kms:CancelKeyDeletion",
            "kms:Create*",
            "kms:Enable*",
            "kms:Put*",
            "kms:Revoke*",
            "kms:TagResource",
            "kms:UntagResource",
            "kms:Update*",
          ]
          resources = ["*"]
        },
        {
          sid = "ChangeTheProdAccount"
          actions = [
            "organizations:MoveAccount",
            "organizations:TagResource",
            "organizations:UntagResource",
          ]
          resources = ["*"]
        },
        {
          sid     = "ChangeTheSopsRoleAndPolicies"
          actions = ["iam:*"]
          resources = [
            "arn:aws:iam::*:policy/iam-policy-kms-sops",
            "arn:aws:iam::*:role/iam-role-sops",
            "arn:aws:iam::*:user/tnwks-init-user",
          ]
        },
        {
          # The seal role of effort 0012: its create, with its boundary and
          # tags, and its delete for a revert. No action that gives it a
          # policy or changes its trust: its one grant is in the key policy.
          sid = "MakeTheSealRole"
          actions = [
            "iam:CreateRole",
            "iam:DeleteRole",
            "iam:TagRole",
          ]
          resources = ["arn:aws:iam::*:role/iam-role-sops-seal"]
        },
      ]
    }

    # This root. Its apply role trusts prod and state-admin until the change
    # of step 4 of the first evening removes prod (Design Doc 4.1.13).
    "bootstrap/state" = {
      admin              = true
      apply_environments = ["prod", "state-admin"]
    }

    "prod/aws" = {
      chain_role_name = "tnwks-org-init-role"
      management = {
        iam_role_names         = ["tnwks-budget-action", "tnwks-grafana-budget-reader", "tnwks-security-audit"]
        budget_names           = ["tnwks-monthly-aws"]
        cloudtrail_trail_names = ["tnwks-organization-trail"]
      }
    }

    # The bucket for copies of outside sources (effort 0023). CI plans it with
    # a read-only session of the chained role, and the owner applies it from his
    # desktop. So it has a plan role and no apply role.
    "prod/source-copies" = {
      owner_applied   = true
      chain_role_name = "tnwks-org-init-role"
    }

    "prod/cloudflare"   = {}
    "prod/github"       = {}
    "prod/healthchecks" = {}
    "prod/mikrotik"     = {}
    "prod/unifi"        = {}
  }
}
