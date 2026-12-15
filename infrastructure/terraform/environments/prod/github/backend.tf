## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The state bucket of bootstrap/state, under this root's own key (effort 0018
## of the CoE, contract C1). CI plans on PRs and applies on merge
## (terraform.yaml) on the self-hosted tnwks-ops-runner, with this root's own
## role from its GitHub OIDC login, once TERRAFORM_GITHUB_ENABLED is true. It
## reads the token from SOPS with the CI age key. `task github:plan|apply` is
## break-glass only.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/github/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  # Ephemeral resources (data.tf) need Terraform 1.10 or later, and the S3
  # lock file 1.11 or later.
  required_version = ">= 1.11"
}
