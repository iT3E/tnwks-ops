## ---------------------------------------------------------------------------------------------------------------------
## VERSIONS
## The AWS provider at the version that the other AWS roots lock, pinned exactly.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.72.0"
    }
  }
}
