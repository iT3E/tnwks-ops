## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The S3 state bucket (environments/bootstrap/state) holds the state, at the
## key prod/cloudflare/terraform.tfstate, locked by its lock file (effort 0018).
## terraform.yaml plans and applies it (.github/ci/domains.toml).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/cloudflare/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  # Ephemeral resources (providers.tf) need Terraform 1.10 or later.
  required_version = ">= 1.11"
}
