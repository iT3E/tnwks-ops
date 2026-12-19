## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## Terraform Cloud holds the state; runs execute where Terraform is invoked
## (workspace execution mode `local`, modules/tfc/workspaces.tf), which is the
## self-hosted tnwks-ops-runner: terraform.yaml plans on PRs (ci.yaml),
## applies on merge (deploy.yaml). It reads the API key from SOPS with the
## CI age key. `task healthchecks:plan|apply` is break-glass only.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/healthchecks/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
