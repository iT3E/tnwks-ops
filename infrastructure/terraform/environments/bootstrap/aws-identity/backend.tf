## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The S3 state bucket (environments/bootstrap/state) holds the state, at the
## key bootstrap/aws-identity/terraform.tfstate, locked by its lock file (effort 0018).
## It plans and applies only in .github/workflows/state-move.yaml, in the
## environment state-admin (Design Doc 4.1.13).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "bootstrap/aws-identity/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  required_version = ">= 1.11"
}
