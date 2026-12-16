## ---------------------------------------------------------------------------------------------------------------------
## PROVIDERS
## The management account, with the SSO admin session of the owner (AWS_PROFILE). No key in code.
## The region is in code (contract C1): the Identity Center instance and the SOPS key are there.
## ---------------------------------------------------------------------------------------------------------------------

provider "aws" {
  region = "us-west-2"
}
