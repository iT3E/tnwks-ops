## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## The bucket for copies of outside sources (effort 0023). modules/aws/source-copies holds the
## resources, this file the values. CI plans this root, and only the owner applies it.
## ---------------------------------------------------------------------------------------------------------------------

module "source_copies" {
  source = "../../../modules/aws/source-copies"

  # Section 4.1.1 of the Design Doc: a lock of 91 days, and a removal after 92.
  default_retention_days = var.default_retention_days
  lock_cap_days          = 91
  expiration_days        = 92

  admin_permission_set_name = "AdministratorAccess"
  ci_role_name              = "tnwks-org-init-role"

  # The prod AWS root makes this role (task 2.5 of effort 0023).
  job_role_name = "tnwks-rolesanywhere-source-copies-upload"

  read_only_session = var.read_only_session
}
