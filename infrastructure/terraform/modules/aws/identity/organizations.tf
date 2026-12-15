## ---------------------------------------------------------------------------------------------------------------------
## ORGANIZATIONS
## The prod member account inside the AWS organization.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_organizations_account" "prod_aws_account" {
  name              = "tnwks-ops-aws-prod"
  email             = var.aws_account_prod_email
  close_on_deletion = true
  role_name         = "tnwks-org-init-role"

  # With close_on_deletion, a destroy of this account closes it: no replace and no destroy
  # (Design Doc 4.1.7 of effort 0018).
  lifecycle {
    prevent_destroy = true
  }
}
