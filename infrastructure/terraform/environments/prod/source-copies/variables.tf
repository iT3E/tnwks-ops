## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## The login of the provider.
## ---------------------------------------------------------------------------------------------------------------------

variable "prod_profile" {
  description = "The named AWS profile with a login in the prod account. CI sets tnwks-prod (tf_vars in .github/ci/domains.toml). The owner sets the profile of his SSO admin login."
  type        = string
}

variable "prod_account_id" {
  description = "The prod account. CI sets it from the repository secret AWS_PROD_ACCOUNT_ID, so no account number is written in the code."
  type        = string
}
