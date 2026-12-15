## ---------------------------------------------------------------------------------------------------------------------
## IMPORTS
## Effort 0018 of the CoE: this root starts on an empty state key, so its
## checks import with no action. The import ID of a check is its UUID, which
## is part of its UUID ping URL, so no ID is written here: a read-only GET of
## the healthchecks.io checks list, by check name, gives each ID at plan time
## (the restapi provider in providers.tf). The first apply then replaces the
## checks: the replace list of this root in .github/ci/domains.toml, and its
## entry in plan-gate.toml. The change after the first apply takes this file,
## the restapi provider and plan-gate.toml out again.
## ---------------------------------------------------------------------------------------------------------------------

data "restapi_object" "check" {
  for_each = local.checks

  path         = "/api/v3/checks"
  search_path  = "/api/v3/checks/"
  results_key  = "checks"
  search_key   = "name"
  search_value = each.key
  id_attribute = "uuid"
}

import {
  for_each = local.checks

  to = module.healthchecks.healthchecksio_check.this[each.key]
  id = data.restapi_object.check[each.key].id
}
