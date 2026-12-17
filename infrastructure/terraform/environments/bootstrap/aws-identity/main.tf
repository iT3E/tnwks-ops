## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## AWS Organizations, Identity Center and the KMS key backing SOPS.
## ---------------------------------------------------------------------------------------------------------------------

module "identity" {
  source = "../../../modules/aws/identity"

  # Step 0 of effort 0018 (Design Doc 4.1.13): the temporary role that
  # applies bootstrap/state on local state. Its trust admits the prod
  # environment and ends 12 hours after the plan of the step 0 run. The
  # change after step 0, on the same evening, sets this to null, which
  # deletes the role. The names are those of bootstrap/state.
  ci_trail_read = {
    role_names        = ["tnwks-tf-bootstrap-state-apply", "tnwks-tf-bootstrap-state-plan"]
    trail_bucket_name = "tnwks-ops-terraform-state-trail"
  }

  step0_role = {
    name                 = "tnwks-step0-bootstrap-state"
    environment          = "prod"
    expires_at           = timeadd(plantimestamp(), "12h")
    github_repository    = "iT3E/tnwks-ops"
    github_repository_id = "636416946"
    state_bucket_name    = "tnwks-ops-terraform-state"
    trail_bucket_name    = "tnwks-ops-terraform-state-trail"
    trail_name           = "tnwks-terraform-state-trail"
    ci_role_name_prefix  = "tnwks-tf"
    boundary_policy_name = "tnwks-tf-boundary"
  }
}
