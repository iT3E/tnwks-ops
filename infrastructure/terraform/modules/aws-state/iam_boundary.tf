## ---------------------------------------------------------------------------------------------------------------------
## IAM: THE PERMISSIONS BOUNDARY
## The boundary of each CI role (Design Doc 4.1.13 and task 1.5 of effort 0018). It allows each
## action, so the policy of each role still sets its rights, and caps them only with the denies
## below. Each CI role carries it, and each role or user that a CI role makes must carry it.
## The apply role of the state root is the one role that may change it, the bucket policy, and
## the policies and boundary of a CI role. A boundary works only in its own account: the roles
## of the prod account are outside it, and so are the SSO admin role, the HCP run role, the
## temporary role of step 0 (its own policy holds the same denies) and the SOPS role.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_iam_policy" "boundary" {
  name        = var.boundary_policy_name
  description = "Permissions boundary of the CI roles of Terraform (effort 0018)"
  policy      = data.aws_iam_policy_document.boundary.json
}

data "aws_iam_policy_document" "boundary" {
  statement {
    sid       = "AllowEachAction"
    actions   = ["*"]
    resources = ["*"]
  }

  # No role or user is made outside the boundary.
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
      values   = [local.boundary_arn]
    }
  }

  # No role or user leaves the boundary.
  statement {
    sid    = "DenyLeavingTheBoundary"
    effect = "Deny"
    actions = [
      "iam:DeleteRolePermissionsBoundary",
      "iam:DeleteUserPermissionsBoundary",
    ]
    resources = ["*"]
  }

  # No CI role deletes the boundary, the apply role of the state root too
  # (task 1.5, checked by bin/terraform-boundary-check).
  statement {
    sid       = "DenyDeletingTheBoundary"
    effect    = "Deny"
    actions   = ["iam:DeletePolicy"]
    resources = [local.boundary_arn]
  }

  # Only the apply role of the state root changes the boundary otherwise.
  statement {
    sid    = "DenyChangesOfTheBoundary"
    effect = "Deny"
    actions = [
      "iam:CreatePolicyVersion",
      "iam:DeletePolicyVersion",
      "iam:SetDefaultPolicyVersion",
      "iam:TagPolicy",
      "iam:UntagPolicy",
    ]
    resources = [local.boundary_arn]

    condition {
      test     = "ArnNotEquals"
      variable = "aws:PrincipalArn"
      values   = [local.state_root_apply_role_arn]
    }
  }

  # Only the apply role of the state root changes the bucket policy (Q14 a).
  statement {
    sid    = "DenyChangesOfTheStateBucketPolicy"
    effect = "Deny"
    actions = [
      "s3:DeleteBucketPolicy",
      "s3:PutBucketPolicy",
    ]
    resources = ["arn:aws:s3:::${var.bucket_name}"]

    condition {
      test     = "ArnNotEquals"
      variable = "aws:PrincipalArn"
      values   = [local.state_root_apply_role_arn]
    }
  }

  # No CI role deletes or turns off a KMS key, the SOPS key too.
  statement {
    sid    = "DenyKeyDeletion"
    effect = "Deny"
    actions = [
      "kms:DisableKey",
      "kms:ScheduleKeyDeletion",
    ]
    resources = ["*"]
  }

  # No CI role closes the prod account or takes it out of the organization.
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

  # No CI role widens its own rights: only the apply role of the state root
  # changes the policies and the boundary of a CI role, and its own policy
  # denies that on itself (iam_policies.tf).
  statement {
    sid    = "DenyChangesOfTheCiRolePolicies"
    effect = "Deny"
    actions = [
      "iam:AttachRolePolicy",
      "iam:DeleteRolePermissionsBoundary",
      "iam:DeleteRolePolicy",
      "iam:DetachRolePolicy",
      "iam:PutRolePermissionsBoundary",
      "iam:PutRolePolicy",
    ]
    resources = [local.ci_role_arn_pattern]

    condition {
      test     = "ArnNotEquals"
      variable = "aws:PrincipalArn"
      values   = [local.state_root_apply_role_arn]
    }
  }
}
