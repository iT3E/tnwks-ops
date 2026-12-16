## ---------------------------------------------------------------------------------------------------------------------
## IAM: THE RIGHTS OF EACH CI ROLE
## In the bucket: list the prefix of its root, read the key of its root, and take and give
## back the lock file beside it. The apply role also writes the key; the plan role cannot.
## Outside the bucket: only what the root itself needs (prod/aws). The 5 network and SaaS
## roots need AWS only for their state.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  # What the plan of prod/aws reads of the objects that its management
  # provider manages: the organization and its policies, the budget, the cost
  # allocation tags, the organization trail, and the IAM roles and the GitHub
  # OIDC provider of this account.
  management_read_actions = [
    "budgets:Describe*",
    "budgets:ListTagsForResource",
    "budgets:ViewBudget",
    "ce:ListCostAllocationTags",
    "cloudtrail:Describe*",
    "cloudtrail:Get*",
    "cloudtrail:List*",
    "iam:GetOpenIDConnectProvider",
    "iam:GetPolicy",
    "iam:GetPolicyVersion",
    "iam:GetRole",
    "iam:GetRolePolicy",
    "iam:ListAttachedRolePolicies",
    "iam:ListOpenIDConnectProviderTags",
    "iam:ListOpenIDConnectProviders",
    "iam:ListPolicies",
    "iam:ListPolicyVersions",
    "iam:ListRolePolicies",
    "iam:ListRoleTags",
    "organizations:Describe*",
    "organizations:List*",
  ]
}

data "aws_iam_policy_document" "ci" {
  for_each = local.roles

  # Terraform lists the workspace prefix (env:/) before it reads the key. The
  # IfExists form lets a read of a key that does not exist yet get 404, not
  # 403, so the first plan of a root against its empty key works.
  statement {
    sid       = "ListThePrefixOfTheRoot"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
    condition {
      test     = "StringLikeIfExists"
      variable = "s3:prefix"
      values   = ["${each.value.root}/*", "env:/*"]
    }
  }

  statement {
    sid       = "ReadTheKeyOfTheRoot"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/${local.state_keys[each.value.root]}"]
  }

  # A plan takes the lock too, so the plan role writes the lock file.
  statement {
    sid       = "TakeAndGiveBackTheLock"
    actions   = ["s3:DeleteObject", "s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/${local.state_keys[each.value.root]}.tflock"]
  }

  dynamic "statement" {
    for_each = each.value.kind == "apply" ? [each.value.root] : []
    content {
      sid       = "WriteTheKeyOfTheRoot"
      actions   = ["s3:PutObject"]
      resources = ["${aws_s3_bucket.state.arn}/${local.state_keys[statement.value]}"]
    }
  }

  # prod/aws: its providers chain into the prod organization role. Any
  # account of this organization, so no account number is written here.
  dynamic "statement" {
    for_each = each.value.chain_role_name == null ? [] : [each.value.chain_role_name]
    content {
      sid       = "ChainIntoTheOrganizationRole"
      actions   = ["sts:AssumeRole"]
      resources = ["arn:aws:iam::*:role/${statement.value}"]
      condition {
        test     = "StringEquals"
        variable = "aws:ResourceOrgID"
        values   = ["$${aws:PrincipalOrgID}"]
      }
    }
  }

  dynamic "statement" {
    for_each = each.value.management == null ? [] : [each.value.management]
    content {
      sid       = "ReadTheManagementObjects"
      actions   = local.management_read_actions
      resources = ["*"]
    }
  }

  # The apply role of prod/aws changes the objects that its management
  # provider manages, and only those where IAM can name them.
  dynamic "statement" {
    for_each = each.value.management != null && each.value.kind == "apply" ? [each.value.management] : []
    content {
      sid     = "ChangeTheManagementRolesAndOidcProvider"
      actions = ["iam:*"]
      resources = concat(
        [for name in statement.value.iam_role_names : "arn:aws:iam::${local.account_id}:role/${name}"],
        ["arn:aws:iam::${local.account_id}:oidc-provider/token.actions.githubusercontent.com"],
      )
    }
  }

  dynamic "statement" {
    for_each = each.value.management != null && each.value.kind == "apply" ? [each.value.management] : []
    content {
      sid     = "ChangeTheManagementBudgets"
      actions = ["budgets:*"]
      resources = flatten([
        for name in statement.value.budget_names : [
          "arn:aws:budgets::${local.account_id}:budget/${name}",
          "arn:aws:budgets::${local.account_id}:budget/${name}/action/*",
        ]
      ])
    }
  }

  dynamic "statement" {
    for_each = each.value.management != null && each.value.kind == "apply" ? [each.value.management] : []
    content {
      sid       = "ChangeTheManagementTrails"
      actions   = ["cloudtrail:*"]
      resources = [for name in statement.value.cloudtrail_trail_names : "arn:aws:cloudtrail:*:${local.account_id}:trail/${name}"]
    }
  }

  dynamic "statement" {
    for_each = each.value.management != null && each.value.kind == "apply" ? [each.value.management] : []
    content {
      sid = "ChangeTheOrganizationPoliciesAndCostTags"
      actions = [
        "ce:UpdateCostAllocationTagsStatus",
        "organizations:CreatePolicy",
        "organizations:DeletePolicy",
        "organizations:DisableAWSServiceAccess",
        "organizations:DisablePolicyType",
        "organizations:EnableAWSServiceAccess",
        "organizations:EnablePolicyType",
        "organizations:TagResource",
        "organizations:UntagResource",
        "organizations:UpdatePolicy",
      ]
      resources = ["*"]
    }
  }

  # An organization trail needs the service-linked role of CloudTrail.
  dynamic "statement" {
    for_each = each.value.management != null && each.value.kind == "apply" ? [each.value.management] : []
    content {
      sid       = "MakeTheCloudTrailServiceLinkedRole"
      actions   = ["iam:CreateServiceLinkedRole"]
      resources = ["arn:aws:iam::${local.account_id}:role/aws-service-role/cloudtrail.amazonaws.com/*"]
      condition {
        test     = "StringEquals"
        variable = "iam:AWSServiceName"
        values   = ["cloudtrail.amazonaws.com"]
      }
    }
  }

  # The state root (bootstrap/state) applies this module: both of its roles
  # read the 2 buckets, the CI roles, the boundary and the trail.
  dynamic "statement" {
    for_each = each.value.state_root ? [each.value.root] : []
    content {
      sid = "ReadTheBucketSettings"
      actions = [
        "s3:GetAccelerateConfiguration",
        "s3:GetAnalyticsConfiguration",
        "s3:GetBucket*",
        "s3:GetEncryptionConfiguration",
        "s3:GetIntelligentTieringConfiguration",
        "s3:GetInventoryConfiguration",
        "s3:GetLifecycleConfiguration",
        "s3:GetMetricsConfiguration",
        "s3:GetReplicationConfiguration",
      ]
      resources = [aws_s3_bucket.state.arn, aws_s3_bucket.trail.arn]
    }
  }

  dynamic "statement" {
    for_each = each.value.state_root ? [each.value.root] : []
    content {
      sid = "ReadTheRolesTheBoundaryAndTheTrail"
      actions = [
        "cloudtrail:DescribeTrails",
        "cloudtrail:GetEventSelectors",
        "cloudtrail:GetInsightSelectors",
        "cloudtrail:GetTrail",
        "cloudtrail:GetTrailStatus",
        "cloudtrail:ListTags",
        "cloudtrail:ListTrails",
        "iam:GetOpenIDConnectProvider",
        "iam:GetPolicy",
        "iam:GetPolicyVersion",
        "iam:GetRole",
        "iam:GetRolePolicy",
        "iam:ListAttachedRolePolicies",
        "iam:ListInstanceProfilesForRole",
        "iam:ListOpenIDConnectProviders",
        "iam:ListPolicyTags",
        "iam:ListPolicyVersions",
        "iam:ListRolePolicies",
        "iam:ListRoleTags",
      ]
      resources = ["*"]
    }
  }

  # bin/terraform-boundary-check simulates each CI role against its policies
  # and the boundary after step 0 (task 1.5). Read only.
  dynamic "statement" {
    for_each = each.value.state_root ? [each.value.root] : []
    content {
      sid       = "SimulateTheCiRoles"
      actions   = ["iam:SimulatePrincipalPolicy"]
      resources = [local.ci_role_arn_pattern]
    }
  }

  # Its apply role changes them, and is the one CI role that changes the
  # bucket settings and the boundary (Q14 a). The settings only: no delete
  # of a bucket, a bucket policy or an old version, which stay with the SSO
  # admin role. Its access to the objects of the bucket stays the key of its
  # own root.
  dynamic "statement" {
    for_each = each.value.state_root && each.value.kind == "apply" ? [each.value.root] : []
    content {
      sid = "ChangeTheBucketSettings"
      actions = [
        "s3:PutBucketOwnershipControls",
        "s3:PutBucketPolicy",
        "s3:PutBucketPublicAccessBlock",
        "s3:PutBucketTagging",
        "s3:PutBucketVersioning",
        "s3:PutEncryptionConfiguration",
        "s3:PutLifecycleConfiguration",
      ]
      resources = [aws_s3_bucket.state.arn, aws_s3_bucket.trail.arn]
    }
  }

  dynamic "statement" {
    for_each = each.value.state_root && each.value.kind == "apply" ? [each.value.root] : []
    content {
      sid       = "ChangeTheCiRolesAndTheBoundary"
      actions   = ["iam:*"]
      resources = [local.ci_role_arn_pattern, local.boundary_arn]
    }
  }

  dynamic "statement" {
    for_each = each.value.state_root && each.value.kind == "apply" ? [each.value.root] : []
    content {
      sid       = "ChangeTheTrail"
      actions   = ["cloudtrail:*"]
      resources = [local.trail_arn]
    }
  }

  # The statements of the root (bootstrap/aws-identity): the objects that it
  # manages. plan_statements go into both roles, apply_statements into the
  # apply role only.
  dynamic "statement" {
    for_each = each.value.plan_statements
    content {
      sid       = statement.value.sid
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }

  dynamic "statement" {
    for_each = each.value.kind == "apply" ? each.value.apply_statements : []
    content {
      sid       = statement.value.sid
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }

  # An apply role with the reach of an admin also holds the denies of the
  # boundary in its own policy, and may not change its own policies or
  # boundary (task 1.5). Only the apply role of the state root may change its
  # own trust: the change of step 4 removes prod from it. The apply role of
  # aws-identity never changes its own trust, so that is denied to it too.
  dynamic "statement" {
    for_each = each.value.admin && each.value.kind == "apply" ? [local.boundary_arn] : []
    content {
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
        values   = [statement.value]
      }
    }
  }

  dynamic "statement" {
    for_each = each.value.admin && each.value.kind == "apply" ? [each.value.arn] : []
    content {
      sid    = "DenyLeavingTheBoundary"
      effect = "Deny"
      actions = [
        "iam:DeleteRolePermissionsBoundary",
        "iam:DeleteUserPermissionsBoundary",
      ]
      resources = ["*"]
    }
  }

  dynamic "statement" {
    for_each = each.value.admin && each.value.kind == "apply" ? [each.value.arn] : []
    content {
      sid    = "DenyChangesOfTheOwnRole"
      effect = "Deny"
      actions = concat([
        "iam:AttachRolePolicy",
        "iam:DeleteRolePermissionsBoundary",
        "iam:DeleteRolePolicy",
        "iam:DetachRolePolicy",
        "iam:PutRolePermissionsBoundary",
        "iam:PutRolePolicy",
      ], each.value.state_root ? [] : ["iam:UpdateAssumeRolePolicy"])
      resources = [statement.value]
    }
  }
}
