## ---------------------------------------------------------------------------------------------------------------------
## VERSIONS
## The AWS provider at the version that the other AWS roots lock, pinned exactly. A newer
## version is a change of its own, after the rebuild of the state.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.72.0"
    }
  }
}
