## ---------------------------------------------------------------------------------------------------------------------
## TFE WORKSPACES
## Workspaces and their settings. Each maps to one environment root under
## infrastructure/terraform/environments/.
##
## working_directory is a path relative to the root of the uploaded
## configuration directory, which is infrastructure/terraform, so the value is
## environments/<root> and never the full repo path. Leaving it unset makes
## Terraform Cloud run from the configuration root, where no backend or
## provider config exists, so every run for that workspace fails.
## ---------------------------------------------------------------------------------------------------------------------

resource "tfe_workspace" "tnwks-ops-aws-identity" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-ops-aws-identity"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/bootstrap/aws-identity"
}

resource "tfe_workspace_settings" "tnwks-ops-aws-identity_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-ops-aws-identity.id
  execution_mode = "remote"
}

resource "tfe_workspace" "tnwks-ops-aws-prod" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-ops-aws-prod"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/prod/aws"
}

resource "tfe_workspace_settings" "tnwks-ops-aws-prod_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-ops-aws-prod.id
  execution_mode = "remote"
}

# RouterOS is reachable only from inside the LAN, so Terraform Cloud holds the
# state and the run executes wherever `terraform` is invoked (a workstation, or
# later a self-hosted runner). Remote execution could never reach the router.
resource "tfe_workspace" "tnwks-mikrotik-prod" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-mikrotik-prod"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/prod/mikrotik"
}

resource "tfe_workspace_settings" "tnwks-mikrotik-prod_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-mikrotik-prod.id
  execution_mode = "local"
}

# The UniFi controller (networking/unifi on homelab-wsl) is reachable only from
# the LAN, so this runs locally like the MikroTik workspace.
resource "tfe_workspace" "tnwks-unifi-prod" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-unifi-prod"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/prod/unifi"
}

resource "tfe_workspace_settings" "tnwks-unifi-prod_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-unifi-prod.id
  execution_mode = "local"
}

# healthchecks.io is a public API, but the key is read from SOPS with the CI
# age key on the self-hosted runner (terraform.yaml), so
# execution is local, like the MikroTik and UniFi workspaces.
resource "tfe_workspace" "tnwks-healthchecks-prod" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-healthchecks-prod"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/prod/healthchecks"
}

resource "tfe_workspace_settings" "tnwks-healthchecks-prod_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-healthchecks-prod.id
  execution_mode = "local"
}

# Cloudflare is a public API, but the credentials are read from SOPS with the
# CI age key on the self-hosted runner (terraform.yaml), so
# execution is local. Renamed from tnwks-cloudflare-prod_old and moved into
# this project on 2026-11-04; same workspace, so the state is unchanged.
resource "tfe_workspace" "tnwks-cloudflare-prod" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-cloudflare-prod"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/prod/cloudflare"
}

resource "tfe_workspace_settings" "tnwks-cloudflare-prod_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-cloudflare-prod.id
  execution_mode = "local"
}

# The iT3E GitHub account's repositories and their settings. GitHub is a
# public API, but the token is read from SOPS with the CI age key on the
# self-hosted runner (terraform.yaml), so execution is local, like the
# Cloudflare workspace.
resource "tfe_workspace" "tnwks-github-prod" {
  # Effort 0018: the next change deletes this workspace; its state is on S3.
  force_delete = true

  name              = "tnwks-github-prod"
  organization      = var.tfc_organization
  project_id        = tfe_project.tfe_project_aws.id
  working_directory = "environments/prod/github"
}

resource "tfe_workspace_settings" "tnwks-github-prod_workspace_settings" {
  workspace_id   = tfe_workspace.tnwks-github-prod.id
  execution_mode = "local"
}
