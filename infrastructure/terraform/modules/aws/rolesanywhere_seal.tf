## ---------------------------------------------------------------------------------------------------------------------
## IAM ROLES ANYWHERE: THE SEAL ROLE
## Effort 0012 (Design Doc 4.1.4), in the form of tnwks-rolesanywhere-sops (rolesanywhere.tf): the same
## trust anchor and CA, a separate role and profile. A certificate whose CN is in common_names gets a
## session that may only assume iam-role-sops-seal of the management account, which encrypts with the
## SOPS key and decrypts nothing (identity/seal_role.tf). Off when rolesanywhere_seal is null.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  rolesanywhere_seal_enabled = local.rolesanywhere_enabled && var.rolesanywhere_seal != null
}

data "aws_iam_policy_document" "rolesanywhere_sops_seal_trust" {
  count = local.rolesanywhere_seal_enabled ? 1 : 0

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole", "sts:TagSession", "sts:SetSourceIdentity"]
    principals {
      type        = "Service"
      identifiers = ["rolesanywhere.amazonaws.com"]
    }
    # Only certificates presented through this trust anchor...
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_rolesanywhere_trust_anchor.tnwks[0].arn]
    }
    # ...and only the allowlisted certificate subjects.
    condition {
      test     = "StringEquals"
      variable = "aws:PrincipalTag/x509Subject/CN"
      values   = var.rolesanywhere_seal.common_names
    }
  }
}

resource "aws_iam_role" "rolesanywhere_sops_seal" {
  count = local.rolesanywhere_seal_enabled ? 1 : 0

  name                 = "tnwks-rolesanywhere-sops-seal"
  description          = "Roles Anywhere role: may only assume iam-role-sops-seal, which encrypts SOPS files and decrypts none"
  assume_role_policy   = data.aws_iam_policy_document.rolesanywhere_sops_seal_trust[0].json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "rolesanywhere_sops_seal" {
  count = local.rolesanywhere_seal_enabled ? 1 : 0

  # The hop also needs sts:SetSourceIdentity and sts:TagSession, as in
  # rolesanywhere.tf.
  statement {
    effect    = "Allow"
    actions   = ["sts:AssumeRole", "sts:SetSourceIdentity", "sts:TagSession"]
    resources = [var.rolesanywhere_seal.seal_role_arn]
  }
}

resource "aws_iam_role_policy" "rolesanywhere_sops_seal" {
  count = local.rolesanywhere_seal_enabled ? 1 : 0

  name   = "assume-seal-role"
  role   = aws_iam_role.rolesanywhere_sops_seal[0].id
  policy = data.aws_iam_policy_document.rolesanywhere_sops_seal[0].json
}

resource "aws_rolesanywhere_profile" "sops_seal" {
  count = local.rolesanywhere_seal_enabled ? 1 : 0

  name             = "tnwks-ops-sops-seal"
  enabled          = true
  role_arns        = [aws_iam_role.rolesanywhere_sops_seal[0].arn]
  duration_seconds = 3600
}
