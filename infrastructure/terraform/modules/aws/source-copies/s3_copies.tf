## ---------------------------------------------------------------------------------------------------------------------
## S3: THE BUCKET FOR COPIES OF OUTSIDE SOURCES
## Versions and Object Lock are on from the creation of the bucket. Each new object version gets the
## default retention, in compliance mode: nobody can shorten that lock. A lifecycle rule removes a
## copy after its lock (section 4.1.1 of the Design Doc of effort 0023).
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_s3_bucket" "copies" {
  bucket              = local.bucket_name
  object_lock_enabled = true
  tags                = local.tags
}

resource "aws_s3_bucket_ownership_controls" "copies" {
  bucket = aws_s3_bucket.copies.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "copies" {
  bucket                  = aws_s3_bucket.copies.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "copies" {
  bucket = aws_s3_bucket.copies.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Object Lock turns versioning on at the creation of the bucket, and it can't
# be suspended. Declared so that a plan shows it.
resource "aws_s3_bucket_versioning" "copies" {
  bucket = aws_s3_bucket.copies.id
  versioning_configuration {
    status = "Enabled"
  }
}

# A change of days is an update in place, never a new bucket.
resource "aws_s3_bucket_object_lock_configuration" "copies" {
  bucket              = aws_s3_bucket.copies.id
  object_lock_enabled = "Enabled"

  rule {
    default_retention {
      mode = "COMPLIANCE"
      days = var.default_retention_days
    }
  }

  depends_on = [aws_s3_bucket_versioning.copies]
}

resource "aws_s3_bucket_lifecycle_configuration" "copies" {
  bucket = aws_s3_bucket.copies.id

  # The current version gets a delete marker, and the version under it goes one
  # day later. An older version goes as soon as its lock ends: a lifecycle
  # rule can't delete a locked version.
  rule {
    id     = "expire-copies"
    status = "Enabled"
    filter {}
    expiration {
      days = var.expiration_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }

  # Then the delete marker that has no version left under it. A separate rule:
  # S3 refuses expired_object_delete_marker together with days.
  rule {
    id     = "expire-delete-markers"
    status = "Enabled"
    filter {}
    expiration {
      expired_object_delete_marker = true
    }
  }

  # The parts of an upload that never finished have no lock.
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.copies]
}

## ---------------------------------------------------------------------------------------------------------------------
## The bucket policy. It grants nothing: each role gets its access from its own policy. It refuses:
##   - plain HTTP, to every principal;
##   - each action but a read, a list and an add, to every principal but the SSO admin role and the root user of this
##     account. So a change of the policy, the lock, the versions and the lifecycle, a delete of an object or of a
##     version, and a retention or a hold on an object stay with those two. tnwks-org-init-role is refused too;
##   - a read of an object, to every principal but those two;
##   - an add, to every principal but those two and the role of the copy job;
##   - to the role of the copy job, each action but an add and a list;
##   - to every principal, a lock of more than lock_cap_days days, and an event hold.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_policy_document" "copies_bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      local.bucket_arn,
      "${local.bucket_arn}/*",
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

  # By exception, so that an action that S3 adds later is refused too. The next
  # two statements narrow the read and the add.
  statement {
    sid    = "DenyEachChangeToAllButTheOwner"
    effect = "Deny"
    not_actions = [
      "s3:AbortMultipartUpload",
      "s3:Get*",
      "s3:List*",
      "s3:PutObject",
    ]
    resources = [
      local.bucket_arn,
      "${local.bucket_arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "ArnNotLike"
      variable = "aws:PrincipalArn"
      values   = local.owner_principals
    }
  }

  # A CI plan reads the settings of the bucket and no object. It can list the
  # keys: the provider finds the bucket with s3:ListBucket.
  statement {
    sid       = "DenyObjectReadsToAllButTheOwner"
    effect    = "Deny"
    actions   = ["s3:GetObject*"]
    resources = ["${local.bucket_arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "ArnNotLike"
      variable = "aws:PrincipalArn"
      values   = local.owner_principals
    }
  }

  statement {
    sid    = "DenyAddsToAllButTheJobAndTheOwner"
    effect = "Deny"
    actions = [
      "s3:AbortMultipartUpload",
      "s3:PutObject",
    ]
    resources = ["${local.bucket_arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "ArnNotLike"
      variable = "aws:PrincipalArn"
      values   = concat(local.owner_principals, [local.job_role_arn])
    }
  }

  # The parts of a multipart upload belong to an add. The job sets no lock: the
  # default retention does.
  statement {
    sid    = "DenyTheJobAllButAddAndList"
    effect = "Deny"
    not_actions = [
      "s3:AbortMultipartUpload",
      "s3:GetBucketLocation",
      "s3:ListBucket",
      "s3:ListBucketMultipartUploads",
      "s3:ListBucketVersions",
      "s3:ListMultipartUploadParts",
      "s3:PutObject",
    ]
    resources = [
      local.bucket_arn,
      "${local.bucket_arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:PrincipalArn"
      values   = [local.job_role_arn]
    }
  }

  # A request with no retention has no value for the key, so the condition is
  # false and the add goes on with the default retention.
  statement {
    sid    = "DenyLockOverCap"
    effect = "Deny"
    actions = [
      "s3:PutObject",
      "s3:PutObjectRetention",
    ]
    resources = ["${local.bucket_arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "NumericGreaterThan"
      variable = "s3:object-lock-remaining-retention-days"
      values   = [tostring(var.lock_cap_days)]
    }
  }

  # While an event hold is on, S3 moves the date of the lock on, past what the
  # cap checks at the request (as the photo archive does).
  statement {
    sid    = "DenyEventHold"
    effect = "Deny"
    actions = [
      "s3:PutObject",
      "s3:PutObjectRetention",
    ]
    resources = ["${local.bucket_arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "StringEquals"
      variable = "s3:object-lock-event-hold"
      values   = ["ON"]
    }
  }
}

# Last, after each setting. A plan reads each value of the preconditions, so a
# policy that would lock the wrong principal out stops in the plan.
resource "aws_s3_bucket_policy" "copies" {
  bucket = aws_s3_bucket.copies.id
  policy = data.aws_iam_policy_document.copies_bucket.json

  lifecycle {
    precondition {
      condition     = local.admin_role_stays_allowed
      error_message = "The account must have exactly one SSO admin role, and the bucket policy must let it through."
    }
    precondition {
      condition     = var.read_only_session || local.login_stays_allowed
      error_message = "The bucket policy would lock out the login of this run. Use the SSO admin login in the prod account."
    }
    precondition {
      condition     = local.ci_role_is_denied
      error_message = "The bucket policy must refuse a change to the role of the CI plan."
    }
  }

  depends_on = [
    aws_s3_bucket_lifecycle_configuration.copies,
    aws_s3_bucket_object_lock_configuration.copies,
    aws_s3_bucket_ownership_controls.copies,
    aws_s3_bucket_public_access_block.copies,
    aws_s3_bucket_server_side_encryption_configuration.copies,
  ]
}
