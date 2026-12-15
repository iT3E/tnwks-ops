## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## The state bucket of each Terraform root, its policy, the CI roles of each root and the
## trail of the bucket. modules/aws-state holds the resources, this file the values.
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

  # The 6 roots that CI plans and applies. prod/aws chains into the prod
  # account and manages objects of this account; the 5 network and SaaS roots
  # need AWS only for their state.
  ci_roots = {
    "prod/aws" = {
      chain_role_name = "tnwks-org-init-role"
      management = {
        iam_role_names         = ["tnwks-budget-action", "tnwks-grafana-budget-reader", "tnwks-security-audit"]
        budget_names           = ["tnwks-monthly-aws"]
        cloudtrail_trail_names = ["tnwks-organization-trail"]
      }
    }
    "prod/cloudflare"   = {}
    "prod/github"       = {}
    "prod/healthchecks" = {}
    "prod/mikrotik"     = {}
    "prod/unifi"        = {}
  }

  # The roots that only the owner applies, with the SSO admin login.
  hand_roots = ["bootstrap/aws-identity", "bootstrap/state"]
}
