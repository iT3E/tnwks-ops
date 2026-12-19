## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The S3 bucket of bootstrap/state holds the state, locked by a lock file
## (effort 0018 moved it there from HCP Terraform). Runs execute on the
## self-hosted tnwks-ops-runner: terraform.yaml plans on PRs (ci.yaml),
## applies on merge (deploy.yaml), once TERRAFORM_GITHUB_ENABLED is true. It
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
  # The S3 lock file needs Terraform 1.11 or later.
  required_version = ">= 1.11"
}
