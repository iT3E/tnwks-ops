## ---------------------------------------------------------------------------------------------------------------------
## IAM: THE CI ROLES
## Two roles for each CI root (C2): a plan role for a pull request and the drift run, and an
## apply role for the apply job on main. A root with owner_applied has the plan role only. Each trusts the GitHub OIDC provider of this account
## with the audience, the repository ID and the subject, as the budget reader role does
## (modules/aws/billing/reader.tf). Each carries the permissions boundary (iam_boundary.tf), so
## each is made after it.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_policy_document" "ci_trust" {
  for_each = local.roles

  statement {
    sid     = "GitHubActions"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:repository_id"
      values   = [var.github_repository_id]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = local.role_subjects[each.key]
    }
  }
}

resource "aws_iam_role" "ci" {
  for_each = local.roles

  name                 = each.value.name
  description          = each.value.kind == "plan" ? "Terraform plan of ${each.value.root}: pull requests and the drift run" : "Terraform apply of ${each.value.root}: main, in ${join(" or ", each.value.apply_environments)}"
  assume_role_policy   = data.aws_iam_policy_document.ci_trust[each.key].json
  permissions_boundary = aws_iam_policy.boundary.arn
}

resource "aws_iam_role_policy" "ci" {
  for_each = local.roles

  name   = "terraform"
  role   = aws_iam_role.ci[each.key].id
  policy = data.aws_iam_policy_document.ci[each.key].json
}
