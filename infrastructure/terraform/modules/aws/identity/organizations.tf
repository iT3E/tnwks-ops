## ---------------------------------------------------------------------------------------------------------------------
## ORGANIZATIONS
## The prod member account inside the AWS organization.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_organizations_account" "prod_aws_account" {
  name              = "tnwks-ops-aws-prod"
  email             = var.aws_account_prod_email
  close_on_deletion = true
  role_name         = "tnwks-org-init-role"

  # The Organizations API does not return role_name, and the provider replaces the account
  # when it changes. After an import, the first plan would replace the account, and with
  # close_on_deletion its destroy would close it (Design Doc 4.1.7 of effort 0018).
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [role_name]
  }
}
