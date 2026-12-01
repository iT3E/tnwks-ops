## ---------------------------------------------------------------------------------------------------------------------
## COGNITO: HOUSEHOLD MEMBERS
## The members of aws_cognito_user_group.household (cognito.tf) beyond the
## admin: the web app of the household agents lets in only that group.
## ---------------------------------------------------------------------------------------------------------------------

# The second adult (the viewer account), into household.
resource "aws_cognito_user_in_group" "viewer_in_household" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.household.name
  username     = aws_cognito_user.viewer.username
}
