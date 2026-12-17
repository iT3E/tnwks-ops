## ---------------------------------------------------------------------------------------------------------------------
## ORGANIZATIONS
## The prod member account inside the AWS organization.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_organizations_account" "prod_aws_account" {
  name              = local.prod_account_name
  email             = local.prod_account_email
  close_on_deletion = true
  role_name         = "tnwks-org-init-role"

  # With close_on_deletion, a destroy closes the account. The Organizations
  # API does not return role_name, and the provider replaces the account when
  # it changes, so a state without it would plan a replace (Design Doc 4.1.7
  # and 4.1.13 of effort 0018).
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [role_name]
  }
}
