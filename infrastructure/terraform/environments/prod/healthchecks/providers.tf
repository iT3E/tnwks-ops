## ---------------------------------------------------------------------------------------------------------------------
## PROVIDERS
## healthchecks.io API. The key is the project's read-write API key
## (Project Settings > API Access), from secrets.sops.yaml.
## ---------------------------------------------------------------------------------------------------------------------

provider "healthchecksio" {
  api_key = ephemeral.sops_file.secrets.data["api_key"]
}

# Only for the import IDs of imports.tf: a read-only GET of the checks list
# with the same key. It goes out with imports.tf after the first apply.
provider "restapi" {
  uri = "https://healthchecks.io"

  headers = {
    "X-Api-Key" = ephemeral.sops_file.secrets.data["api_key"]
  }
}
