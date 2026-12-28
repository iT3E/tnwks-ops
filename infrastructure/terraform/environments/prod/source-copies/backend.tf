## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The state bucket of bootstrap/state, under the key of this root, locked by its lock file. CI reads
## the key with the plan role. Only the SSO admin role of the management account writes it.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/source-copies/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
