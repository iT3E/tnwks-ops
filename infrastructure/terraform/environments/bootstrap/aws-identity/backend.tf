## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The state bucket of bootstrap/state, under the key of this root (contract C1 of effort 0018).
## The owner plans and applies this root by hand with the SSO admin login of the management
## account. It is not a CI root (README.md).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "bootstrap/aws-identity/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
