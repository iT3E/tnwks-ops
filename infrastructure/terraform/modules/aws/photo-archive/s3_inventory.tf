## ---------------------------------------------------------------------------------------------------------------------
## S3: THE INVENTORY BUCKET
## No photo, and no lock. Two prefixes:
##   inventory/                S3 Inventory of the archive bucket, weekly, each version with its lock fields. 90 days
##   seed-records/<user key>/  the done record of each export, from the seed Job. Kept
## The audit Job reads both (the audit role). The seed Job writes and reads only seed-records/ (the upload role).
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_s3_bucket" "inventory" {
  bucket = local.inventory_bucket_name
  tags   = local.tags
}

resource "aws_s3_bucket_ownership_controls" "inventory" {
  bucket = aws_s3_bucket.inventory.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "inventory" {
  bucket                  = aws_s3_bucket.inventory.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "inventory" {
  bucket = aws_s3_bucket.inventory.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# No rule on seed-records/: the done records stay.
resource "aws_s3_bucket_lifecycle_configuration" "inventory" {
  bucket = aws_s3_bucket.inventory.id

  rule {
    id     = "expire-inventory"
    status = "Enabled"
    filter {
      prefix = "inventory/"
    }
    expiration {
      days = 90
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
}

# S3 Inventory writes under inventory/ for the archive bucket of this account
# only: the policy of the AWS docs ("Grant permissions for S3 Inventory and S3
# analytics"), kept to the one prefix. The last statement refuses plain HTTP.
data "aws_iam_policy_document" "inventory_bucket" {
  statement {
    sid       = "AllowInventoryDelivery"
    actions   = ["s3:PutObject"]
    resources = ["${local.inventory_bucket_arn}/inventory/*"]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = [local.archive_bucket_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }
  }

  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      local.inventory_bucket_arn,
      "${local.inventory_bucket_arn}/*",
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
}

resource "aws_s3_bucket_policy" "inventory" {
  bucket = aws_s3_bucket.inventory.id
  policy = data.aws_iam_policy_document.inventory_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.inventory]
}

# Each object version, delete markers too, each week. With "All" versions the
# CSV always has the version ID, IsLatest and the delete marker flag (the AWS
# docs, "Amazon S3 Inventory list"); the lock fields are optional fields. The
# first report can take 48 hours.
resource "aws_s3_bucket_inventory" "archive" {
  bucket                   = aws_s3_bucket.archive.id
  name                     = "weekly-all-versions"
  included_object_versions = "All"

  schedule {
    frequency = "Weekly"
  }

  optional_fields = [
    "Size",
    "LastModifiedDate",
    "StorageClass",
    "ETag",
    "IsMultipartUploaded",
    "EncryptionStatus",
    "ObjectLockRetainUntilDate",
    "ObjectLockMode",
    "ObjectLockLegalHoldStatus",
    # Empty unless an object has an event hold, which the archive bucket
    # policy refuses: the audit can show that none has one.
    "ObjectLockEventHoldStatus",
  ]

  destination {
    bucket {
      format     = "CSV"
      bucket_arn = aws_s3_bucket.inventory.arn
      account_id = local.account_id
      prefix     = "inventory"
      encryption {
        sse_s3 {}
      }
    }
  }

  depends_on = [aws_s3_bucket_policy.inventory]
}
