## ---------------------------------------------------------------------------------------------------------------------
## VERSIONS
## Provider requirements. Version pinning belongs to the calling environment.
## One provider: the prod account, in its default Region (us-west-2).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}
