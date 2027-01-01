## ---------------------------------------------------------------------------------------------------------------------
## PROVIDERS
## The prod account, with the login that var.prod_profile names. On the desktop of the owner: his SSO
## admin login in the prod account. In a CI plan: profile 2 of the job (contract C8 of effort 0018),
## the session of tnwks-org-init-role that the AWS ReadOnlyAccess policy narrows. The provider assumes
## no role itself. allowed_account_ids stops a login in another account.
## ---------------------------------------------------------------------------------------------------------------------

provider "aws" {
  region              = "us-west-2"
  profile             = var.prod_profile
  allowed_account_ids = [var.prod_account_id]
}
