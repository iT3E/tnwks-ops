## ---------------------------------------------------------------------------------------------------------------------
## S3: THE ARCHIVE BUCKET
## The Takeout zip files of both libraries, in Deep Archive (the seed Job sets
## the storage class on each upload). Object Lock is on from the creation of
## the bucket, and it can never go off. The default retention
## (var.default_retention_days) was off until M3: an object was locked only by a
## request that locked it. From M3 each new object version gets it. The pilot
## under pilot/, written before M3, has no lock and goes after 30 days.
##
##   takeout/<user key>/<export date>/   the zip files of each export
##   immich/<user key>/, immich-db/      a feed through Immich, if the rule chooses it
##   pilot/                              phase 2 only
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_s3_bucket" "archive" {
  bucket              = local.archive_bucket_name
  object_lock_enabled = true
  tags                = local.tags
}

resource "aws_s3_bucket_ownership_controls" "archive" {
  bucket = aws_s3_bucket.archive.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "archive" {
  bucket                  = aws_s3_bucket.archive.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "archive" {
  bucket = aws_s3_bucket.archive.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Object Lock turns versioning on at the creation of the bucket, and it can't
# be suspended. Declared so that a plan shows it.
resource "aws_s3_bucket_versioning" "archive" {
  bucket = aws_s3_bucket.archive.id
  versioning_configuration {
    status = "Enabled"
  }
}

# No rule while default_retention_days is null: Object Lock is on, with no
# default. With a number, each new object version gets that many days in
# COMPLIANCE mode. Nobody can shorten that lock, the root user neither.
resource "aws_s3_bucket_object_lock_configuration" "archive" {
  bucket              = aws_s3_bucket.archive.id
  object_lock_enabled = "Enabled"

  dynamic "rule" {
    for_each = var.default_retention_days == null ? [] : [var.default_retention_days]
    content {
      default_retention {
        mode = "COMPLIANCE"
        days = rule.value
      }
    }
  }

  lifecycle {
    # A default retention while pilot/ is open would lock the pilot for a
    # year, past its lifecycle rule. M3 sets both in the same merge.
    precondition {
      condition     = var.default_retention_days == null || !var.pilot_open
      error_message = "Set pilot_open = false in the same change that sets default_retention_days (README, \"The ramp\")."
    }
  }

  depends_on = [aws_s3_bucket_versioning.archive]
}

resource "aws_s3_bucket_lifecycle_configuration" "archive" {
  bucket = aws_s3_bucket.archive.id

  # A seed pod that stops in a zip leaves its parts. The next night uploads
  # the zip again from the start.
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  # The pilot goes 30 days after its upload: the current version gets a
  # delete marker, the version under it goes one day later. A locked version
  # stays until its lock ends (a lifecycle rule can't delete it).
  rule {
    id     = "expire-pilot"
    status = "Enabled"
    filter {
      prefix = "pilot/"
    }
    expiration {
      days = 30
    }
    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }

  # Then the delete marker that has no version left under it. A separate
  # rule: S3 refuses expired_object_delete_marker together with days.
  rule {
    id     = "expire-pilot-delete-markers"
    status = "Enabled"
    filter {
      prefix = "pilot/"
    }
    expiration {
      expired_object_delete_marker = true
    }
  }

  depends_on = [aws_s3_bucket_versioning.archive]
}

## ---------------------------------------------------------------------------------------------------------------------
## The bucket policy. It grants nothing: each role gets its access from its own policy (iam_policies.tf). It refuses:
##   - plain HTTP, to every principal;
##   - to the four archive roles: a delete of an object (so also a delete marker) or of the bucket, a legal hold, a
##     bypass of Governance mode, an ACL, and each change of the bucket policy, the lifecycle, versioning, the Object
##     Lock settings, the public access block, the encryption, the inventory, the object ownership and the tags. Not
##     the retention of an object, which the extend role sets;
##   - to every principal: a retention of more than retention_cap_days days, on an upload and on a retention request,
##     and an event hold (a variable retention, whose date S3 moves on while the hold is on, past the cap).
## The Terraform role and the root user are not in the second list: a change of this policy goes through a plan, and a
## change of the policy or the lock settings fires the Loki rule on the trail stream (WS3).
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_policy_document" "archive_bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      local.archive_bucket_arn,
      "${local.archive_bucket_arn}/*",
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

  statement {
    sid    = "DenyArchiveRolesDeleteAndSettings"
    effect = "Deny"
    actions = [
      "s3:DeleteObject",
      "s3:DeleteObjectVersion",
      "s3:PutObjectLegalHold",
      "s3:BypassGovernanceRetention",
      "s3:PutBucketPolicy",
      "s3:DeleteBucketPolicy",
      "s3:PutLifecycleConfiguration",
      "s3:PutBucketVersioning",
      "s3:PutBucketObjectLockConfiguration",
      "s3:DeleteBucket",
      "s3:PutBucketPublicAccessBlock",
      "s3:PutEncryptionConfiguration",
      "s3:PutInventoryConfiguration",
      "s3:PutBucketOwnershipControls",
      "s3:PutBucketAcl",
      "s3:PutObjectAcl",
      "s3:PutBucketTagging",
    ]
    resources = [
      local.archive_bucket_arn,
      "${local.archive_bucket_arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:PrincipalArn"
      values   = values(local.role_arns)
    }
  }

  # A request with no retention has no value for the key, so the condition is
  # false and the upload goes on: the cap holds only on requests that set a
  # retention. A default retention is at most 365 days (variables.tf).
  statement {
    sid    = "DenyRetentionOverCap"
    effect = "Deny"
    actions = [
      "s3:PutObject",
      "s3:PutObjectRetention",
    ]
    resources = ["${local.archive_bucket_arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "NumericGreaterThan"
      variable = "s3:object-lock-remaining-retention-days"
      values   = [tostring(local.retention_cap_days)]
    }
  }

  # While an event hold is on, S3 moves the retain-until date on, past what a
  # retention cap checks at the request (the AWS docs, "Setting limits on
  # retention periods with a bucket policy"). The archive uses fixed dates
  # only, so no request may set a hold. A release (OFF) stays allowed.
  statement {
    sid    = "DenyEventHold"
    effect = "Deny"
    actions = [
      "s3:PutObject",
      "s3:PutObjectRetention",
    ]
    resources = ["${local.archive_bucket_arn}/*"]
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

resource "aws_s3_bucket_policy" "archive" {
  bucket = aws_s3_bucket.archive.id
  policy = data.aws_iam_policy_document.archive_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.archive]
}
