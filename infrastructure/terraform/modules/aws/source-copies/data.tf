## ---------------------------------------------------------------------------------------------------------------------
## DATA
## The account, the login of this run, and the SSO admin role that the account really has. locals.tf
## compares them with the principals that the bucket policy lets through.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_caller_identity" "current" {}

# The IAM role behind the login of this run, with its path.
data "aws_iam_session_context" "current" {
  arn = data.aws_caller_identity.current.arn
}

# Identity Center makes this role and gives its name a random suffix.
data "aws_iam_roles" "admin" {
  name_regex  = "^AWSReservedSSO_${var.admin_permission_set_name}_[0-9a-f]+$"
  path_prefix = "/aws-reserved/sso.amazonaws.com/"
}
