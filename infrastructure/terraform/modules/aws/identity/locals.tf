## ---------------------------------------------------------------------------------------------------------------------
## LOCALS
## Shared local values.
## ---------------------------------------------------------------------------------------------------------------------

locals {
  tags = {
    Environment = "prod"
    # Add more tags as needed.
  }
}

locals {
  identity_store_id = tolist(data.aws_ssoadmin_instances.ssoadmin_instance.identity_store_ids)[0]
  instance_arn      = tolist(data.aws_ssoadmin_instances.ssoadmin_instance.arns)[0]
}

locals {
  # The email of the prod account comes from the Organizations API, by the
  # name of the account, so no file of this repository holds it (step 0.1,
  # Design Doc 4.1.13 of effort 0018). No match, or 2, stops the plan.
  prod_account_name = "tnwks-ops-aws-prod"
  # sensitive(): the email stays out of plan output, as it was when it came
  # from a sensitive workspace variable; without it the state marks it
  # sensitive and every plan updates the account and the SSO user.
  prod_account_email = sensitive(one([
    for account in data.aws_organizations_organization.current.accounts : account.email
    if account.name == local.prod_account_name
  ]))
}
