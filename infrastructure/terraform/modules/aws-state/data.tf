## ---------------------------------------------------------------------------------------------------------------------
## DATA
## ---------------------------------------------------------------------------------------------------------------------

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

# The GitHub OIDC provider of this account. prod/aws manages it
# (modules/aws/billing/reader.tf). This module only reads it, so no second
# provider is made.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}
