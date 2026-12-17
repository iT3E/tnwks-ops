## ---------------------------------------------------------------------------------------------------------------------
## VARIABLES
## The input of the way back of step 0 (task 1.6 of effort 0018).
## ---------------------------------------------------------------------------------------------------------------------

variable "bucket_policy_enabled" {
  description = "false holds the bucket policy back. Only the first apply of step 0 sets it, on local state with the temporary role (README.md)."
  type        = bool
  default     = true
  nullable    = false
}
