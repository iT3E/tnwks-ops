## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## The login, and the retention that the first apply sets to 1 day (docs/operations/source-copies.md).
## ---------------------------------------------------------------------------------------------------------------------

variable "prod_profile" {
  description = "The named AWS profile with a login in the prod account. CI sets tnwks-prod (tf_vars in .github/ci/domains.toml). The owner sets the profile of his SSO admin login."
  type        = string
}

variable "prod_account_id" {
  description = "The prod account. CI sets it from the repository secret AWS_PROD_ACCOUNT_ID, so no account number is written in the code."
  type        = string
}

variable "read_only_session" {
  description = "CI sets true in the plan and drift jobs: the login of the run is then the read-only session, which the bucket policy does not let through."
  type        = bool
  default     = false
  nullable    = false
}

variable "default_retention_days" {
  description = "The default lock of each new object version, in days. The first apply sets 1 for a test."
  type        = number
  default     = 91
  nullable    = false
}
