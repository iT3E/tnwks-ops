## ---------------------------------------------------------------------------------------------------------------------
## KMS
## Customer-managed key used to encrypt SOPS secrets in this repo. A plain key and alias in place
## of the registry module, so that prevent_destroy guards them (OQ-016 of effort 0018). The key
## policy is the one that the module made: its default statement, then the 2 statements below.
## The moved blocks of the root (moved.tf) move them from the module addresses.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_kms_key" "sops" {
  deletion_window_in_days = 7
  description             = "Used by sops"
  enable_key_rotation     = false
  is_enabled              = true
  key_usage               = "ENCRYPT_DECRYPT"
  multi_region            = true
  policy                  = data.aws_iam_policy_document.kms_sops.json

  tags = local.tags

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_kms_alias" "sops" {
  name          = "alias/kms-sops"
  target_key_id = aws_kms_key.sops.key_id

  lifecycle {
    prevent_destroy = true
  }
}

data "aws_iam_policy_document" "kms_sops" {
  # The default statement of the module: the account may use and manage the key.
  statement {
    sid       = "Default"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  statement {
    sid    = "Allow administration of the key"
    effect = "Allow"

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringLike"
      variable = "aws:PrincipalArn"
      values   = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/aws-reserved/sso.amazonaws.com/${data.aws_region.current.name}/AWSReservedSSO_AdministratorAccess_*"]
    }

    actions = [
      "kms:Create*",
      "kms:Describe*",
      "kms:Enable*",
      "kms:List*",
      "kms:Put*",
      "kms:Update*",
      "kms:Revoke*",
      "kms:Disable*",
      "kms:Get*",
      "kms:Delete*",
      "kms:TagResource",
      "kms:UntagResource",
      "kms:ScheduleKeyDeletion",
      "kms:CancelKeyDeletion",
    ]

    resources = ["*"]
  }

  statement {
    sid    = "Allow use of the key"
    effect = "Allow"

    principals {
      type        = "AWS"
      identifiers = [module.iam_assumable_role_sops.arn]
    }

    actions = [
      "kms:Encrypt",
      "kms:Decrypt",
      "kms:ReEncrypt*",
      "kms:GenerateDataKey*",
      "kms:DescribeKey",
    ]

    resources = ["*"]
  }
}
