## ---------------------------------------------------------------------------------------------------------------------
## S3: THE STATE BUCKET
## One key for each root (C1). Versions on, and an old version expires a set number of days
## after a newer one. Private, encrypted by S3 (SSE-S3), and prevent_destroy, so a plan cannot
## destroy it. The policy denies plain HTTP and each principal but the CI roles and the SSO
## admin role, leaves a delete of the bucket, its policy or an old version to the SSO admin
## role, leaves the settings that bootstrap/state manages to the SSO admin role and the apply
## role of the state root (Q14 a of effort 0018), and keeps the keys of each root to the roles
## of that root.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_s3_bucket" "state" {
  bucket = var.bucket_name

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Each write of a key or of its lock file leaves an old version. Old versions
# expire, and so do the delete markers that are left with no old version.
resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = var.noncurrent_version_expiration_days
    }
    expiration {
      expired_object_delete_marker = true
    }
  }

  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.state]
}

data "aws_iam_policy_document" "state_bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.state.arn,
      "${aws_s3_bucket.state.arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  # Only the CI roles and the SSO admin role reach the bucket at all.
  statement {
    sid     = "DenyEachPrincipalThatIsNotNamed"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.state.arn,
      "${aws_s3_bucket.state.arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "ArnNotLike"
      variable = "aws:PrincipalArn"
      values   = concat([for role in aws_iam_role.ci : role.arn], [local.admin_role_pattern])
    }
  }

  # A delete of the bucket, of its policy or of an old version: only the SSO
  # admin role.
  statement {
    sid    = "DenyBucketDeletesToAllButTheAdmin"
    effect = "Deny"
    actions = [
      "s3:DeleteBucket*",
      "s3:DeleteObjectVersion",
    ]
    resources = [
      aws_s3_bucket.state.arn,
      "${aws_s3_bucket.state.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "ArnNotLike"
      variable = "aws:PrincipalArn"
      values   = [local.admin_role_pattern]
    }
  }

  # Each change of the bucket settings: only the SSO admin role and the
  # apply role of the state root (Q14 a of effort 0018).
  statement {
    sid    = "DenyBucketChangesToAllButTheAdminAndTheStateRoot"
    effect = "Deny"
    actions = [
      "s3:PutAccelerateConfiguration",
      "s3:PutAnalyticsConfiguration",
      "s3:PutBucket*",
      "s3:PutEncryptionConfiguration",
      "s3:PutIntelligentTieringConfiguration",
      "s3:PutInventoryConfiguration",
      "s3:PutLifecycleConfiguration",
      "s3:PutMetricsConfiguration",
      "s3:PutReplicationConfiguration",
    ]
    resources = [
      aws_s3_bucket.state.arn,
      "${aws_s3_bucket.state.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "ArnNotLike"
      variable = "aws:PrincipalArn"
      values   = [local.admin_role_pattern, local.state_root_apply_role_arn]
    }
  }

  # The apply role of the state root: on the bucket itself only reads and
  # the settings that bootstrap/state manages (policy, versions, encryption,
  # lifecycle, public access block, ownership controls and tags). Its key
  # is an object, so this statement does not reach it.
  statement {
    sid    = "DenyTheStateRootEachBucketChangeButItsSettings"
    effect = "Deny"
    not_actions = [
      "s3:Get*",
      "s3:List*",
      "s3:PutBucketOwnershipControls",
      "s3:PutBucketPolicy",
      "s3:PutBucketPublicAccessBlock",
      "s3:PutBucketTagging",
      "s3:PutBucketVersioning",
      "s3:PutEncryptionConfiguration",
      "s3:PutLifecycleConfiguration",
    ]
    resources = [aws_s3_bucket.state.arn]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:PrincipalArn"
      values   = [local.state_root_apply_role_arn]
    }
  }

  # The keys of each root: only the roles of that root and the SSO admin
  # role, even with a fault in the IAM policy of another role. A root with
  # owner_applied has its plan role only, which cannot write the key.
  dynamic "statement" {
    for_each = local.state_keys
    content {
      sid       = "DenyTheKeysOf${replace(statement.key, "/[^0-9A-Za-z]/", "")}ToOtherRoles"
      effect    = "Deny"
      actions   = ["s3:DeleteObject*", "s3:GetObject*", "s3:PutObject*"]
      resources = ["${aws_s3_bucket.state.arn}/${statement.key}/*"]
      principals {
        type        = "*"
        identifiers = ["*"]
      }
      condition {
        test     = "ArnNotLike"
        variable = "aws:PrincipalArn"
        values   = concat([for key in local.root_roles[statement.key] : aws_iam_role.ci[key].arn], [local.admin_role_pattern])
      }
    }
  }
}

# Last: once the policy is on, only the SSO admin role changes the bucket,
# and the apply role of the state root only its settings. Step 0 holds it
# back until the state of the state root is in its key (bucket_policy_enabled).
resource "aws_s3_bucket_policy" "state" {
  count = var.bucket_policy_enabled ? 1 : 0

  bucket = aws_s3_bucket.state.id
  policy = data.aws_iam_policy_document.state_bucket.json

  depends_on = [
    aws_s3_bucket_lifecycle_configuration.state,
    aws_s3_bucket_ownership_controls.state,
    aws_s3_bucket_public_access_block.state,
    aws_s3_bucket_server_side_encryption_configuration.state,
    aws_s3_bucket_versioning.state,
  ]
}
