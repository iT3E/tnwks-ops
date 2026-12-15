## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The key prod/unifi/terraform.tfstate of the state bucket that
## environments/bootstrap/state makes (contract C1 of effort 0018), with the
## native lock file, so CI and a run from the desktop never overlap. CI logs in
## to AWS with the roles of this root (GitHub OIDC), the desktop with the SSO
## login. Runs stay on the self-hosted runner and the desktop, because the
## controller is only reachable from inside the LAN.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/unifi/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
