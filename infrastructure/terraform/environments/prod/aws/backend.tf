## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The state bucket of bootstrap/state, under the key of this root (contract C1 of effort 0018).
## CI gives the profile of the role of the root to init (-backend-config, contract C8), so no
## profile is written here. On the machine of the owner his SSO session applies.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/aws/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
