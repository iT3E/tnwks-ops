## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## The inputs of the 2 sessions of contract C8 and of the read-only path of Q1 a (effort 0018).
## ---------------------------------------------------------------------------------------------------------------------

variable "aws_root_profile" {
  description = "The named profile of the role of this root: profile 1 of contract C8, from the OIDC login. CI sets it (TF_VAR_aws_root_profile). On the machine of the owner it stays null, and his SSO session is the source."
  type        = string
  default     = null
}

variable "prod_account_id" {
  description = "The prod account, for the ARN of the prod organization role that the providers assume. CI sets it from the repository secret AWS_PROD_ACCOUNT_ID (D3), so no account number is written in the code."
  type        = string
}

variable "read_only_session" {
  description = "When true, the providers that assume the prod organization role add the AWS ReadOnlyAccess policy as a session policy (Q1 a). CI sets it in the plan and drift jobs."
  type        = bool
  default     = false
  nullable    = false
}
