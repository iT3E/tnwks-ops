## ---------------------------------------------------------------------------------------------------------------------
## VERSIONS
## The provider versions of the lock file, pinned exactly. A newer version is a change of its own,
## after the rebuild of the state.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.72.0"
    }
    sops = {
      source  = "carlpett/sops"
      version = "1.4.1"
    }
  }
}
