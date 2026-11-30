## ---------------------------------------------------------------------------------------------------------------------
## LOCALS
## Names, prefixes and limits that the buckets, the policies and the roles share.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  account_id = data.aws_caller_identity.current.account_id

  # Built from the names, so that a plan shows each policy in full before the
  # buckets exist (a bucket's arn attribute is known only after its creation).
  archive_bucket_name   = "tnwks-photo-archive-${local.account_id}"
  archive_bucket_arn    = "arn:aws:s3:::${local.archive_bucket_name}"
  inventory_bucket_name = "tnwks-photo-archive-inventory-${local.account_id}"
  inventory_bucket_arn  = "arn:aws:s3:::${local.inventory_bucket_name}"

  # Cost allocation: AWS Cost Explorer groups the spend of both buckets by
  # this tag, once it is activated as a cost allocation tag.
  tags = {
    "tnwks:app" = "photo-archive"
  }

  # The prefixes of the archive bucket that the Jobs write. pilot/ is only for
  # phase 2: its lifecycle rule removes it after 30 days (s3_archive.tf).
  archive_prefixes = concat(
    ["takeout/", "immich/", "immich-db/"],
    var.pilot_open ? ["pilot/"] : [],
  )

  # The most days of retention that any request may set (s3_archive.tf). One
  # year from an extension run, plus the slack of a late run.
  retention_cap_days = 400

  # The four roles, built here by name so that the bucket policy can deny
  # them whether or not each one exists (an empty CN list removes a role).
  roles = {
    upload = {
      common_names = var.rolesanywhere_upload_common_names
      description  = "Roles Anywhere role of the photo archive seed Job: put objects under the archive prefixes, put done records. No read of the archive"
    }
    extend = {
      common_names = var.rolesanywhere_extend_common_names
      description  = "Roles Anywhere role of the photo archive extension Job: list object versions and set their retention"
    }
    audit = {
      common_names = var.rolesanywhere_audit_common_names
      description  = "Roles Anywhere role of the photo archive audit Job: read the inventory bucket only"
    }
    restore = {
      common_names = var.rolesanywhere_restore_common_names
      description  = "Roles Anywhere role of a photo archive restore, from the owner's workstation: restore and read archive objects"
    }
  }

  role_names = { for k, _ in local.roles : k => "tnwks-rolesanywhere-photo-archive-${k}" }
  role_arns  = { for k, name in local.role_names : k => "arn:aws:iam::${local.account_id}:role/${name}" }

  enabled_roles = { for k, v in local.roles : k => v if length(v.common_names) > 0 }
}
