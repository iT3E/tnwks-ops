## ---------------------------------------------------------------------------------------------------------------------
## STEP 0: THE TEMPORARY ROLE
## The role that the step 0 job assumes to apply bootstrap/state on local state, before the
## permissions boundary and the CI roles exist (Design Doc 4.1.13 of effort 0018). Its trust
## admits only the GitHub OIDC audience, the repository ID and the subject of one environment,
## and ends at expires_at. Its policy reaches only the objects of bootstrap/state and holds the
## denies of the boundary, because it exists before the boundary. No statement of the bucket
## policy names it, so once the policy is on it reaches no state. The change after step 0, on
## the same evening, sets step0_role to null, which deletes it.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_openid_connect_provider" "github" {
  count = var.step0_role == null ? 0 : 1

  url = "https://token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "step0_trust" {
  count = var.step0_role == null ? 0 : 1

  statement {
    sid     = "GitHubActionsUntilTheEndOfStep0"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github[0].arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_id"
      values   = [var.step0_role.github_repository_id]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.step0_role.github_repository}:environment:${var.step0_role.environment}"]
    }

    condition {
      test     = "DateLessThan"
      variable = "aws:CurrentTime"
      values   = [var.step0_role.expires_at]
    }
  }
}

data "aws_iam_policy_document" "step0" {
  count = var.step0_role == null ? 0 : 1

  # The 2 buckets of bootstrap/state, their settings and the objects of the
  # state bucket: the apply on local state, then the copy into its key.
  statement {
    sid     = "TheStateAndTrailBuckets"
    actions = ["s3:*"]
    resources = [
      "arn:aws:s3:::${var.step0_role.state_bucket_name}",
      "arn:aws:s3:::${var.step0_role.state_bucket_name}/*",
      "arn:aws:s3:::${var.step0_role.trail_bucket_name}",
      "arn:aws:s3:::${var.step0_role.trail_bucket_name}/*",
    ]
  }

  # The CI roles and the boundary. A role without the boundary is denied below.
  statement {
    sid     = "TheCiRolesAndTheBoundary"
    actions = ["iam:*"]
    resources = [
      "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.step0_role.ci_role_name_prefix}-*",
      "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.step0_role.boundary_policy_name}",
    ]
  }

  statement {
    sid       = "TheTrail"
    actions   = ["cloudtrail:*"]
    resources = ["arn:aws:cloudtrail:*:${data.aws_caller_identity.current.account_id}:trail/${var.step0_role.trail_name}"]
  }

  statement {
    sid = "ReadTheTrailsAndTheGitHubOidcProvider"
    actions = [
      "cloudtrail:DescribeTrails",
      "cloudtrail:ListTrails",
      "iam:GetOpenIDConnectProvider",
      "iam:ListOpenIDConnectProviders",
    ]
    resources = ["*"]
  }

  # The denies of the boundary. It makes the boundary, so it has no deny on a
  # change of it.
  statement {
    sid    = "DenyRolesAndUsersOutsideTheBoundary"
    effect = "Deny"
    actions = [
      "iam:CreateRole",
      "iam:CreateUser",
      "iam:PutRolePermissionsBoundary",
      "iam:PutUserPermissionsBoundary",
    ]
    resources = ["*"]

    condition {
      test     = "StringNotEquals"
      variable = "iam:PermissionsBoundary"
      values   = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.step0_role.boundary_policy_name}"]
    }
  }

  statement {
    sid    = "DenyLeavingTheBoundary"
    effect = "Deny"
    actions = [
      "iam:DeleteRolePermissionsBoundary",
      "iam:DeleteUserPermissionsBoundary",
    ]
    resources = ["*"]
  }

  # The apply role of bootstrap/state puts on the bucket policy, after the copy.
  statement {
    sid    = "DenyTheStateBucketPolicy"
    effect = "Deny"
    actions = [
      "s3:DeleteBucketPolicy",
      "s3:PutBucketPolicy",
    ]
    resources = ["arn:aws:s3:::${var.step0_role.state_bucket_name}"]
  }

  statement {
    sid    = "DenyKeyDeletion"
    effect = "Deny"
    actions = [
      "kms:DisableKey",
      "kms:ScheduleKeyDeletion",
    ]
    resources = ["*"]
  }

  statement {
    sid    = "DenyClosingOrRemovingAnAccount"
    effect = "Deny"
    actions = [
      "organizations:CloseAccount",
      "organizations:LeaveOrganization",
      "organizations:RemoveAccountFromOrganization",
    ]
    resources = ["*"]
  }

  # No change of its own role: not its policy, its trust or its time limit.
  statement {
    sid    = "DenyChangesOfTheOwnRole"
    effect = "Deny"
    actions = [
      "iam:AttachRolePolicy",
      "iam:DeleteRolePermissionsBoundary",
      "iam:DeleteRolePolicy",
      "iam:DetachRolePolicy",
      "iam:PutRolePermissionsBoundary",
      "iam:PutRolePolicy",
      "iam:UpdateAssumeRolePolicy",
      "iam:UpdateRole",
    ]
    resources = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.step0_role.name}"]
  }
}

resource "aws_iam_role" "step0" {
  count = var.step0_role == null ? 0 : 1

  name                 = var.step0_role.name
  description          = "Step 0 of effort 0018: applies bootstrap/state on local state, then its bucket policy. Deleted on the same evening"
  assume_role_policy   = data.aws_iam_policy_document.step0_trust[0].json
  max_session_duration = 3600

  # expires_at comes from the time of the plan, so a later plan would show a
  # new one. The role lives for one evening, and the change after step 0
  # deletes it.
  lifecycle {
    ignore_changes = [assume_role_policy]
  }
}

resource "aws_iam_role_policy" "step0" {
  count = var.step0_role == null ? 0 : 1

  name   = "step0"
  role   = aws_iam_role.step0[0].id
  policy = data.aws_iam_policy_document.step0[0].json
}
