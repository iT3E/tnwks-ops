## ---------------------------------------------------------------------------------------------------------------------
## VERSIONS
## Provider version constraints. The lock file holds the versions. The exact pins are a change of
## their own, after the move of the state (effort 0018).
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    sops = {
      source  = "carlpett/sops"
      version = "~> 1.4.0"
    }
  }
}
