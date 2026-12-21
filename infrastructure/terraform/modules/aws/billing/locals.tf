## ---------------------------------------------------------------------------------------------------------------------
## LOCALS
## ---------------------------------------------------------------------------------------------------------------------

locals {
  # The permissions boundary of the CI roles (bootstrap/state), built from its
  # name and the management account, so no account number is written.
  permissions_boundary_arn = var.permissions_boundary_name == null ? null : "arn:aws:iam::${data.aws_caller_identity.management.account_id}:policy/${var.permissions_boundary_name}"
}
