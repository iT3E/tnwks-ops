## ---------------------------------------------------------------------------------------------------------------------
## IAM ROLES ANYWHERE: THE FOUR ROLES OF THE PHOTO ARCHIVE
## Same trust anchor and CA as the backups and the security platform (modules/aws/rolesanywhere.tf), in the same form:
## one role and one profile for each Job, and each role trusts the certificate CNs of its own list. On homelab-wsl-02
## the archive-credentials CronJob turns the upload, extend and audit certificates into 4-hour sessions
## (kubernetes/apps/photo-archive). The restore certificate stays in the owner's password manager.
##
##   upload   the seed Job
##   extend   the extension Job
##   audit    the audit Job
##   restore  a drill or a restore, from the owner's workstation
##
## Removing a CN from its list and applying ends that certificate's access at once. An empty list removes the role and
## its profile. The bucket policy names the roles by ARN, so it holds whether or not each one exists.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_policy_document" "rolesanywhere_trust" {
  for_each = local.enabled_roles

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole", "sts:TagSession", "sts:SetSourceIdentity"]
    principals {
      type        = "Service"
      identifiers = ["rolesanywhere.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [var.rolesanywhere_trust_anchor_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:PrincipalTag/x509Subject/CN"
      values   = each.value.common_names
    }
  }
}

resource "aws_iam_role" "rolesanywhere" {
  for_each = local.enabled_roles

  name                 = local.role_names[each.key]
  description          = each.value.description
  assume_role_policy   = data.aws_iam_policy_document.rolesanywhere_trust[each.key].json
  max_session_duration = 14400
}

resource "aws_iam_role_policy" "rolesanywhere" {
  for_each = local.enabled_roles

  name   = "photo-archive-${each.key}"
  role   = aws_iam_role.rolesanywhere[each.key].id
  policy = local.role_policies[each.key]
}

# 4-hour sessions, like the backups and the security platform.
resource "aws_rolesanywhere_profile" "rolesanywhere" {
  for_each = local.enabled_roles

  name             = "tnwks-ops-photo-archive-${each.key}"
  enabled          = true
  role_arns        = [aws_iam_role.rolesanywhere[each.key].arn]
  duration_seconds = 14400
}
