## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The key prod/mikrotik/terraform.tfstate of the state bucket that
## environments/bootstrap/state makes (contract C1 of effort 0018), with the
## native lock file, so CI and a break-glass run from the desktop never
## overlap. The self-hosted runner plans pull requests and applies on merge to
## main, with the roles of this root (GitHub OIDC). Local tasks are for
## break-glass use, with the AWS SSO login.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/mikrotik/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
