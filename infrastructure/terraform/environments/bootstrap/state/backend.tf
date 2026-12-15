## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The bucket that this root makes, under its own key (C1). The first apply runs on local
## state through a backend_override.tf, and init with -migrate-state then moves the state
## into this key (README.md).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "bootstrap/state/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
