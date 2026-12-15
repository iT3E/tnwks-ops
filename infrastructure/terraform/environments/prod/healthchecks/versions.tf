## ---------------------------------------------------------------------------------------------------------------------
## VERSIONS
## Provider version constraints. restapi is the version that prod/mikrotik
## already locks; imports.tf needs it until the first apply.
## ---------------------------------------------------------------------------------------------------------------------

terraform {
  required_providers {
    healthchecksio = {
      source  = "kristofferahl/healthchecksio"
      version = "~> 2.3"
    }
    restapi = {
      source  = "Mastercard/restapi"
      version = "~> 3.0"
    }
    sops = {
      source  = "carlpett/sops"
      version = "1.4.1"
    }
  }
}
