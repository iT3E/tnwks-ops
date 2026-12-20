## ---------------------------------------------------------------------------------------------------------------------
## PROVIDERS
## https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_accounts_access.html#orgs_manage_accounts_access-cross-account-role
## "The scope of access for this role includes all principals in the management account,"
## 
## Contract C8 of effort 0018. Each provider starts from var.aws_root_profile, profile 1 of the job:
## the role of this root, from the OIDC login. The 2 prod providers then assume the prod
## organization role themselves, one chain each. Profile 2 of the job, the same prod role chained
## by CI, is only for the SOPS reads (AWS_PROFILE): no provider here uses it, so no session is
## chained twice. On the machine of the owner the profile is null and his SSO session is the source.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  prod_role_arn = "arn:aws:iam::${var.prod_account_id}:role/tnwks-org-init-role"

  # The read-only path of Q1 a: in the plan and drift jobs the chained sessions carry the AWS
  # ReadOnlyAccess policy as a session policy, so a write by mistake fails. A session policy only
  # narrows the role.
  prod_session_policy_arns = var.read_only_session ? ["arn:aws:iam::aws:policy/ReadOnlyAccess"] : null
}

provider "aws" {
  region  = "us-west-2"
  profile = var.aws_root_profile

  assume_role {
    role_arn    = local.prod_role_arn
    policy_arns = local.prod_session_policy_arns
  }
}

provider "aws" {
  alias   = "us_east_1"
  region  = "us-east-1"
  profile = var.aws_root_profile

  assume_role {
    role_arn    = local.prod_role_arn
    policy_arns = local.prod_session_policy_arns
  }
}

# The management account of the organization: the session of profile 1 itself, with no role.
# For the organization trail, the audit role, billing and the GitHub OIDC provider.
provider "aws" {
  alias   = "management"
  region  = "us-west-2"
  profile = var.aws_root_profile
}
