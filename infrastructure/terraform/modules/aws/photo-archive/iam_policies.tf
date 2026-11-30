## ---------------------------------------------------------------------------------------------------------------------
## IAM POLICIES
## What each of the four roles may do. Only the restore role reads an archive object. None may delete one or change a
## setting of a bucket: they get no such action here, and the archive bucket policy denies them those actions too
## (s3_archive.tf).
## ---------------------------------------------------------------------------------------------------------------------

# The seed Job (rclone with --s3-no-head --s3-no-check-bucket): list and put
# under the archive prefixes, with the parts of a multipart upload. No
# s3:GetObject on the archive: it compares by the sizes of a list. The done
# records go to seed-records/ of the inventory bucket, and it reads them back.
data "aws_iam_policy_document" "upload" {
  statement {
    sid       = "ListArchivePrefixes"
    actions   = ["s3:ListBucket"]
    resources = [local.archive_bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = [for p in local.archive_prefixes : "${p}*"]
    }
  }

  statement {
    sid = "PutArchivePrefixes"
    actions = [
      "s3:PutObject",
      "s3:AbortMultipartUpload",
      "s3:ListMultipartUploadParts",
    ]
    resources = [for p in local.archive_prefixes : "${local.archive_bucket_arn}/${p}*"]
  }

  statement {
    sid       = "ListSeedRecords"
    actions   = ["s3:ListBucket"]
    resources = [local.inventory_bucket_arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["seed-records/*"]
    }
  }

  statement {
    sid = "ReadWriteSeedRecords"
    actions = [
      "s3:PutObject",
      "s3:GetObject",
    ]
    resources = ["${local.inventory_bucket_arn}/seed-records/*"]
  }
}

# The extension Job: list each object version, read and set its retention,
# under the archive prefixes (pilot/ only while it is open). The bucket policy
# caps each retention at retention_cap_days days.
data "aws_iam_policy_document" "extend" {
  statement {
    sid       = "ListArchiveVersions"
    actions   = ["s3:ListBucketVersions"]
    resources = [local.archive_bucket_arn]
  }

  statement {
    sid = "SetRetention"
    actions = [
      "s3:GetObjectRetention",
      "s3:PutObjectRetention",
    ]
    resources = [for p in local.archive_prefixes : "${local.archive_bucket_arn}/${p}*"]
  }
}

# The audit Job: S3 Inventory and the done records. Keys, sizes, lock fields
# and counts, and no photo.
data "aws_iam_policy_document" "audit" {
  statement {
    sid       = "ListInventory"
    actions   = ["s3:ListBucket"]
    resources = [local.inventory_bucket_arn]
  }

  statement {
    sid       = "ReadInventory"
    actions   = ["s3:GetObject"]
    resources = ["${local.inventory_bucket_arn}/*"]
  }
}

# A drill or a restore, from the owner's workstation: ask S3 to restore an
# object from Deep Archive, then read it.
data "aws_iam_policy_document" "restore" {
  statement {
    sid = "ListArchive"
    actions = [
      "s3:ListBucket",
      "s3:ListBucketVersions",
    ]
    resources = [local.archive_bucket_arn]
  }

  statement {
    sid = "RestoreAndReadArchive"
    actions = [
      "s3:RestoreObject",
      "s3:GetObject",
      "s3:GetObjectVersion",
    ]
    resources = ["${local.archive_bucket_arn}/*"]
  }
}

locals {
  role_policies = {
    upload  = data.aws_iam_policy_document.upload.json
    extend  = data.aws_iam_policy_document.extend.json
    audit   = data.aws_iam_policy_document.audit.json
    restore = data.aws_iam_policy_document.restore.json
  }
}
