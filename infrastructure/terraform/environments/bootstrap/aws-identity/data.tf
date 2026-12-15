## ---------------------------------------------------------------------------------------------------------------------
## DATA
## The email of the prod account, from the SOPS file of this root (OQ-017 of effort 0018). The
## owner writes it under the key aws_account_prod_email. No default stands in for it, so a
## missing value stops the plan instead of planning a new account.
## ---------------------------------------------------------------------------------------------------------------------

data "sops_file" "secrets" {
  source_file = "secrets.sops.yaml"
}
