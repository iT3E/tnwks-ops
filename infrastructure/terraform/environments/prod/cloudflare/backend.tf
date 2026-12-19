## ---------------------------------------------------------------------------------------------------------------------
## BACKEND
## The state bucket of tnwks-ops, under the key of this root (effort 0018 in tnwks-coe, contract C1). CI plans on pull
## requests and applies on merge, on the self-hosted tnwks-ops-runner, with the role of this root (terraform.yaml).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  backend "s3" {
    bucket       = "tnwks-ops-terraform-state"
    key          = "prod/cloudflare/terraform.tfstate"
    region       = "us-west-2"
    use_lockfile = true
  }
  # The native lock file of the S3 backend needs Terraform 1.11 or later.
  required_version = ">= 1.11"
}
