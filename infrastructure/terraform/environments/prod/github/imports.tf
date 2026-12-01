## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## Two public repositories that this root did not manage: the apply adopts
## them as they are (main.tf lists their settings as GitHub has them), then
## adds their ruleset and variable. Take this file out in a later PR, once an
## apply has imported them (docs/operations/github.md).
## ---------------------------------------------------------------------------------------------------------------------

import {
  to = module.github.github_repository.this["tnwks-host-mcp"]
  id = "tnwks-host-mcp"
}

import {
  to = module.github.github_repository.this["tnwks-vault-mcp"]
  id = "tnwks-vault-mcp"
}
