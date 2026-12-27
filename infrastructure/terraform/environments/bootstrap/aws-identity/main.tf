## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## AWS Organizations, Identity Center and the KMS key backing SOPS.
## ---------------------------------------------------------------------------------------------------------------------

module "identity" {
  source = "../../../modules/aws/identity"

  # The CI roles of bootstrap/state read the trail bucket (effort 0018). This
  # grant stays after step 0.
  ci_trail_read = {
    role_names        = ["tnwks-tf-bootstrap-state-apply", "tnwks-tf-bootstrap-state-plan"]
    trail_bucket_name = "tnwks-ops-terraform-state-trail"
  }

  # The seal role of effort 0012 (Design Doc 4.1.4). Its trusted role comes
  # with the session object of that effort (prod/aws); until then no
  # principal can assume it.
  seal_role = {
    name                 = "iam-role-sops-seal"
    trusted_role_name    = "tnwks-rolesanywhere-sops-seal"
    boundary_policy_name = "tnwks-tf-boundary"
  }

  # Step 0 of effort 0018 (Design Doc 4.1.13) is done: null deletes the
  # temporary role and its policy (step0_role.tf), in the same merge as the
  # step0-cleanup entry of .github/ci/state-move.toml.
  step0_role = null
}
