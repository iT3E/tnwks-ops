## ---------------------------------------------------------------------------------------------------------------------
## LOCALS
## Names, the principals of the bucket policy, and the facts that its preconditions read.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  account_id = data.aws_caller_identity.current.account_id

  # Built from the name, so that a plan shows the policy in full before the
  # bucket exists.
  bucket_name = "tnwks-source-copies-${local.account_id}"
  bucket_arn  = "arn:aws:s3:::${local.bucket_name}"

  # Cost allocation, as the photo archive does.
  tags = {
    "tnwks:app" = "source-copies"
  }

  # The two principals that may change the bucket. The pattern of the SSO admin
  # role is the one of modules/aws-state: a new suffix of the role still
  # matches, and only Identity Center makes a role under this path.
  admin_role_pattern = "arn:aws:iam::${local.account_id}:role/aws-reserved/sso.amazonaws.com/*AWSReservedSSO_${var.admin_permission_set_name}_*"
  root_user_arn      = "arn:aws:iam::${local.account_id}:root"
  owner_principals   = [local.admin_role_pattern, local.root_user_arn]

  # The role of the copy job, by name: the prod AWS root makes it later (task
  # 2.5 of effort 0023), and the policy matches it with a condition, so the
  # policy can come first.
  job_role_arn = "arn:aws:iam::${local.account_id}:role/${var.job_role_name}"

  # The role that the CI plan reads the bucket with. It is no owner principal.
  ci_role_arn = "arn:aws:iam::${local.account_id}:role/${var.ci_role_name}"

  # The same patterns as regular expressions, to compare them in a plan as
  # ArnNotLike does in S3 (* is any run of characters).
  owner_regexes = [for p in local.owner_principals : "^${replace(replace(p, ".", "\\."), "*", ".*")}$"]

  # What the preconditions of the bucket policy ask (s3_copies.tf).
  admin_role_arns          = tolist(data.aws_iam_roles.admin.arns)
  admin_role_stays_allowed = length(local.admin_role_arns) == 1 && alltrue([for arn in local.admin_role_arns : anytrue([for r in local.owner_regexes : can(regex(r, arn))])])
  login_stays_allowed      = anytrue([for r in local.owner_regexes : can(regex(r, data.aws_iam_session_context.current.issuer_arn))])
  ci_role_is_denied        = !anytrue([for r in local.owner_regexes : can(regex(r, local.ci_role_arn))])
}
