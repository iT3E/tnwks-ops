## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The S3 state bucket (environments/bootstrap/state) holds the state, at the
## key prod/mikrotik/terraform.tfstate, locked by its lock file (effort 0018).
## terraform.yaml plans and applies it (.github/ci/domains.toml).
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
