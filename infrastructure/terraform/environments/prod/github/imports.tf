## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## Two public repositories that this root did not manage: the apply adopts
## them as they are (main.tf lists their settings as GitHub has them), then
## adds their variable. Take this file out in a later PR, once an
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

# The environment state-admin and its branch policy, made by hand as break
# glass: step 0 of the state move needs them before any apply can run. The
# apply adopts them as main.tf lists them. Take these out with the others.
import {
  to = module.github.github_repository_environment.this["tnwks-ops/state-admin"]
  id = "tnwks-ops:state-admin"
}

import {
  to = module.github.github_repository_environment_deployment_policy.this["tnwks-ops/state-admin/main"]
  id = "tnwks-ops:state-admin:71371753"
}
