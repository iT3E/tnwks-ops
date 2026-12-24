## ---------------------------------------------------------------------------------------------------------------------
## THE SEAL ROLE
## Effort 0012 (Design Doc 4.1.4): encrypts a new SOPS file with the SOPS key and opens none. Its one
## grant is the statement "Allow sealing with the key" of the key policy (kms.tf), so it has no policy
## of its own. One role of the prod account may assume it, as the Roles Anywhere role of the
## workstation assumes iam-role-sops. It carries the boundary of the CI roles, because the apply role
## of this root may make no role without it (modules/aws-state/iam_boundary.tf).
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_policy_document" "sops_seal_trust" {
  statement {
    effect = "Allow"
    # SetSourceIdentity, TagSession: Roles Anywhere sessions carry a source
    # identity and session tags into the role chain.
    actions = ["sts:AssumeRole", "sts:SetSourceIdentity", "sts:TagSession"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${aws_organizations_account.prod_aws_account.id}:root"]
    }

    # By name, so this role can exist before the role that assumes it.
    condition {
      test     = "ArnEquals"
      variable = "aws:PrincipalArn"
      values   = ["arn:aws:iam::${aws_organizations_account.prod_aws_account.id}:role/${var.seal_role.trusted_role_name}"]
    }
  }
}

resource "aws_iam_role" "sops_seal" {
  name                 = var.seal_role.name
  description          = "Encrypts new SOPS files with the SOPS key and decrypts none (effort 0012)"
  assume_role_policy   = data.aws_iam_policy_document.sops_seal_trust.json
  max_session_duration = 3600
  permissions_boundary = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.seal_role.boundary_policy_name}"

  tags = local.tags
}
