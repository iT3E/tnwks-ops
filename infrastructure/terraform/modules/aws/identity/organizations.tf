## ---------------------------------------------------------------------------------------------------------------------
## ORGANIZATIONS
## The prod member account inside the AWS organization.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_organizations_account" "prod_aws_account" {
  name              = "tnwks-ops-aws-prod"
  email             = var.aws_account_prod_email
  close_on_deletion = true
  role_name         = "tnwks-org-init-role"

  # With close_on_deletion, a destroy of this account closes it: no replace and no destroy.
  # The Organizations API does not return role_name, and the provider replaces the account
  # when it changes, so a state without it would plan a replace (Design Doc 4.1.7 of effort 0018).
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [role_name]
  }
}
