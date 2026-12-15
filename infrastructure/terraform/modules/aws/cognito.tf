## ---------------------------------------------------------------------------------------------------------------------
## COGNITO
## User pool, groups, seeded users, resource server, app clients and the
## custom hosted-UI domain. terraform_data resources cover gaps the AWS
## provider does not model yet (MFA config, managed login branding).
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_cognito_user_pool" "tnwks_auth" {
  name           = "tnwks-auth"
  user_pool_tier = "ESSENTIALS"

  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 7
  }

  # MFA + WebAuthn are configured by the terraform_data.cognito_mfa resource
  # via SetUserPoolMfaConfig — the provider's web_authn_configuration block
  # is missing the FactorConfiguration field
  # (hashicorp/terraform-provider-aws#47598), so a native MFA apply is rejected
  # by AWS. sign_in_policy stays here because the provider handles it safely.
  mfa_configuration = "OFF"

  # Cognito requires PASSWORD to remain in allowed_first_auth_factors —
  # AWS rejects pool updates that remove it ("Password should be configured
  # as one of the allowed first auth factors"). This is a Cognito limitation,
  # not a TF provider gap.
  sign_in_policy {
    allowed_first_auth_factors = ["PASSWORD", "WEB_AUTHN"]
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  admin_create_user_config {
    allow_admin_create_user_only = true

    # AWS requires {username} and {####} placeholders in email_message AND
    # sms_message; without both the apply is rejected. {####} is replaced
    # with the temp password, {username} with the Cognito username (== email).
    # We never deliver via SMS (desired_delivery_mediums = ["EMAIL"]) but the
    # API requires sms_message anyway.
    #
    # The passkey link deliberately doesn't pass client_id/redirect_uri:
    # embedding aws_cognito_user_pool_client.oauth2_proxy.id here would create
    # a pool↔client dependency cycle. The bare /passkeys/add URL works fine —
    # Cognito just doesn't auto-redirect after enrollment.
    invite_message_template {
      email_subject = "Welcome to tnwks — finish setting up your account"
      sms_message   = "Your tnwks username is {username} and temporary password is {####}"
      email_message = <<-EOT
        <p>Hi,</p>
        <p>You've been invited to tnwks. To finish setting up your account, visit <a href="https://onboard.tnwks.us/">https://onboard.tnwks.us/</a> and sign in with:</p>
        <ul>
          <li>Username: <code>{username}</code></li>
          <li>Temporary password: <code>{####}</code></li>
        </ul>
        <p>You'll be prompted to set a permanent password and then guided through registering a passkey (Touch ID, Windows Hello, or a hardware key) so future sign-ins are one touch.</p>
      EOT
    }
  }

  schema {
    name                     = "email"
    attribute_data_type      = "String"
    mutable                  = true
    required                 = true
    developer_only_attribute = false

    string_attribute_constraints {
      min_length = 1
      max_length = 256
    }
  }

  deletion_protection = "ACTIVE"

  lifecycle {
    ignore_changes = [
      mfa_configuration,
      software_token_mfa_configuration,
      web_authn_configuration,
    ]
  }
}

resource "terraform_data" "cognito_mfa" {
  triggers_replace = [
    aws_cognito_user_pool.tnwks_auth.id,
    local.cognito_mfa,
    data.aws_region.current.name,
    local.cognito_mfa_role_arn,
  ]

  provisioner "local-exec" {
    when    = create
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${local.cognito_mfa_role_arn} \
        --role-session-name tfc-cognito-mfa \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      aws cognito-idp set-user-pool-mfa-config \
        --region ${data.aws_region.current.name} \
        --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
        --mfa-configuration ON \
        --software-token-mfa-configuration Enabled=true \
        --web-authn-configuration RelyingPartyId=${local.cognito_mfa.relying_party_id},UserVerification=${local.cognito_mfa.user_verification},FactorConfiguration=${local.cognito_mfa.factor_configuration}
    EOT
  }

  # No destroy provisioner: replacement of this resource (e.g. when changing
  # local.cognito_mfa) was setting MFA=OFF *before* the create-side ran, which
  # in turn made aws_cognito_user_pool.tnwks_auth's UpdateUserPool fail with
  # "Cannot turn MFA functionality ON, once the user pool has been created"
  # because the provider tried to push the (TF-state) mfa_configuration back
  # in the same plan. The create provisioner is authoritative for the pool's
  # MFA config either way; on real destroy the pool itself is deletion-
  # protected, so a parting MFA=OFF call serves no purpose.
}

resource "aws_cognito_user_group" "admins" {
  name         = "admins"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "Full access to internal services"
  precedence   = 1
}

resource "aws_cognito_user_group" "viewers" {
  name         = "viewers"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "Read-only access to internal services"
  precedence   = 10
}

resource "aws_cognito_user_group" "agents" {
  name         = "agents"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "Machine-to-machine clients"
  precedence   = 20
}

resource "aws_cognito_user_group" "wazuh_readers" {
  name         = "wazuh-readers"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "Read-only Wazuh dashboard access"
  precedence   = 40
}

resource "aws_cognito_user_in_group" "admin_in_wazuh_readers" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.wazuh_readers.name
  username     = aws_cognito_user.admin.username
}

resource "aws_cognito_user_group" "wazuh_admins" {
  name         = "wazuh-admins"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "Wazuh administrator access"
  precedence   = 41
}

resource "aws_cognito_user_in_group" "admin_in_wazuh_admins" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.wazuh_admins.name
  username     = aws_cognito_user.admin.username
}

# The speech transcripts (kubernetes/apps/production/transcriber): the ingress
# lets in only this group (oauth2-proxy allowed_groups). Its own group rather
# than admins, so a future admin doesn't get household conversations too.
resource "aws_cognito_user_group" "transcriber" {
  name         = "transcriber"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "The speech transcripts and their audio"
  precedence   = 30
}

# The household agents (kubernetes/apps/ai/agents/household): the sign-in
# proxy of their web app lets in only this group. Its own group rather than
# admins, for the same reason as transcriber: an admin does not get the
# household conversations by that role alone. Both adults are members: the
# admin and the second adult (the viewer account).
resource "aws_cognito_user_group" "household" {
  name         = "household"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  description  = "The web app of the household agents"
  precedence   = 32
}

resource "random_password" "admin_temp" {
  length           = 24
  special          = true
  override_special = "!@#$%^&*()-_=+"

  # Rotate the temp password whenever the username changes (e.g. a new
  # admin) or when the pool's auth posture changes (forces a fresh user +
  # invitation email so enrollment starts clean).
  keepers = {
    username     = var.admin_email
    auth_posture = "passkey-as-mfa-with-totp"
    # Bump invite_template when the email body changes to force a fresh
    # invitation send to the existing admin so they see the new template.
    invite_template = "v2-onboard-tnwks-us"
  }
}

resource "aws_cognito_user" "admin" {
  user_pool_id       = aws_cognito_user_pool.tnwks_auth.id
  username           = var.admin_email
  temporary_password = random_password.admin_temp.result

  attributes = {
    email          = var.admin_email
    email_verified = true
  }

  desired_delivery_mediums = ["EMAIL"]

  # On re-applies the user has already rotated this password; don't
  # try to reset it back to the temp value.
  # replace_triggered_by ties user replacement to random_password.admin_temp,
  # so changing the random_password.keepers (auth_posture, username) forces a
  # fresh user + invitation email — which is what we want when flipping the
  # pool's auth posture (e.g. password+TOTP -> WebAuthn-only).
  lifecycle {
    # desired_delivery_mediums acts only at the create, and AWS does not return it (effort 0018).
    ignore_changes = [temporary_password, desired_delivery_mediums]
    replace_triggered_by = [
      random_password.admin_temp,
    ]
  }
}

resource "aws_cognito_user_in_group" "admin_in_admins" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.admins.name
  username     = aws_cognito_user.admin.username
}

resource "aws_cognito_user_in_group" "admin_in_transcriber" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.transcriber.name
  username     = aws_cognito_user.admin.username
}

resource "aws_cognito_user_in_group" "admin_in_household" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.household.name
  username     = aws_cognito_user.admin.username
}

resource "random_password" "viewer_temp" {
  length           = 24
  special          = true
  override_special = "!@#$%^&*()-_=+"

  keepers = {
    username        = var.viewer_email
    auth_posture    = "passkey-as-mfa-with-totp"
    invite_template = "v2-onboard-tnwks-us"
  }
}

resource "aws_cognito_user" "viewer" {
  user_pool_id       = aws_cognito_user_pool.tnwks_auth.id
  username           = var.viewer_email
  temporary_password = random_password.viewer_temp.result

  attributes = {
    email          = var.viewer_email
    email_verified = true
  }

  desired_delivery_mediums = ["EMAIL"]

  lifecycle {
    # desired_delivery_mediums acts only at the create, and AWS does not return it (effort 0018).
    ignore_changes = [temporary_password, desired_delivery_mediums]
    replace_triggered_by = [
      random_password.viewer_temp,
    ]
  }
}

resource "aws_cognito_user_in_group" "viewer_in_viewers" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.viewers.name
  username     = aws_cognito_user.viewer.username
}

# The second adult: in household, so she can open the web app of the
# household agents (oauth2-proxy allowed_groups=household).
resource "aws_cognito_user_in_group" "viewer_in_household" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.household.name
  username     = aws_cognito_user.viewer.username
}

# Kiosk: a shared identity for devices anyone in the house can walk up to
# (the kitchen wall display). In `viewers`, so apps give it their read-only /
# non-admin role (Grafana Viewer, HA user, Mealie user). No invitation email:
# the address isn't a mailbox. Its first sign-in on the device uses the temp
# password (output cognito_kiosk_temp_password) and enrolls its own MFA.
resource "random_password" "kiosk_temp" {
  length           = 24
  special          = true
  override_special = "!@#$%^&*()-_=+"

  keepers = {
    username = var.kiosk_email
  }
}

resource "aws_cognito_user" "kiosk" {
  user_pool_id       = aws_cognito_user_pool.tnwks_auth.id
  username           = var.kiosk_email
  temporary_password = random_password.kiosk_temp.result
  message_action     = "SUPPRESS"

  attributes = {
    email          = var.kiosk_email
    email_verified = true
  }

  lifecycle {
    # message_action acts only at the create, and AWS does not return it (effort 0018).
    ignore_changes = [temporary_password, message_action]
    replace_triggered_by = [
      random_password.kiosk_temp,
    ]
  }
}

resource "aws_cognito_user_in_group" "kiosk_in_viewers" {
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id
  group_name   = aws_cognito_user_group.viewers.name
  username     = aws_cognito_user.kiosk.username
}

resource "aws_cognito_resource_server" "tnwks_api" {
  identifier   = "tnwks-api"
  name         = "tnwks-api"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  scope {
    scope_name        = "read"
    scope_description = "Read access to tnwks internal APIs"
  }

  scope {
    scope_name        = "write"
    scope_description = "Write access to tnwks internal APIs"
  }

  scope {
    scope_name        = "admin"
    scope_description = "Admin access to tnwks internal APIs"
  }
}

resource "aws_cognito_user_pool_client" "oauth2_proxy" {
  name         = "oauth2-proxy"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  generate_secret = true

  # oauth2-proxy fronts two entry hosts off one app client:
  #   - oauth2.internal.tnwks.us → internal apps (Grafana et al.)
  #   - oauth2.tnwks.us          → the public sites platform (sites.tnwks.us)
  # oauth2-proxy derives the callback per entry host (no static redirect_url in
  # its helmrelease), so BOTH callbacks must be registered here or Cognito
  # rejects the public flow with "redirect_uri mismatch".
  # The grafana.internal.tnwks.us entry is the post-enrollment landing for the
  # /passkeys/add managed-login flow.
  callback_urls = [
    "https://oauth2.internal.tnwks.us/oauth2/callback",
    "https://oauth2.tnwks.us/oauth2/callback",
    "https://grafana.internal.tnwks.us/",
  ]
  logout_urls = [
    "https://oauth2.internal.tnwks.us/oauth2/sign_out",
    "https://oauth2.tnwks.us/oauth2/sign_out",
  ]

  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = ["openid", "email", "profile"]

  supported_identity_providers = ["COGNITO"]

  # ALLOW_USER_AUTH enables choice-based auth, which is the only flow that
  # supports passkeys per AWS docs. ALLOW_USER_SRP_AUTH stays as the OIDC
  # path oauth2-proxy uses today.
  explicit_auth_flows = [
    "ALLOW_USER_AUTH",
    "ALLOW_USER_SRP_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]

  access_token_validity  = 24
  id_token_validity      = 24
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # AWS does not return generate_secret, and a change of it replaces the client. After an
  # import the first plan would thus make a new client ID and secret (effort 0018).
  lifecycle {
    ignore_changes = [generate_secret]
  }
}

resource "terraform_data" "oauth2_proxy_managed_login" {
  triggers_replace = [
    aws_cognito_user_pool.tnwks_auth.id,
    aws_cognito_user_pool_client.oauth2_proxy.id,
    data.aws_region.current.name,
    local.cognito_mfa_role_arn,
  ]

  provisioner "local-exec" {
    when    = create
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${local.cognito_mfa_role_arn} \
        --role-session-name tfc-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      # CreateManagedLoginBranding errors with ManagedLoginBrandingExistsException
      # if a branding already exists for the client; check first so re-applies
      # are idempotent.
      existing=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${data.aws_region.current.name} \
        --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
        --client-id ${aws_cognito_user_pool_client.oauth2_proxy.id} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || existing=""
      if [ -z "$existing" ] || [ "$existing" = "None" ]; then
        aws cognito-idp create-managed-login-branding \
          --region ${data.aws_region.current.name} \
          --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
          --client-id ${aws_cognito_user_pool_client.oauth2_proxy.id} \
          --use-cognito-provided-values
      fi
    EOT
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${self.triggers_replace[3]} \
        --role-session-name tfc-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      branding_id=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${self.triggers_replace[2]} \
        --user-pool-id ${self.triggers_replace[0]} \
        --client-id ${self.triggers_replace[1]} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || branding_id=""
      if [ -n "$branding_id" ] && [ "$branding_id" != "None" ]; then
        aws cognito-idp delete-managed-login-branding \
          --region ${self.triggers_replace[2]} \
          --user-pool-id ${self.triggers_replace[0]} \
          --managed-login-branding-id "$branding_id"
      fi
    EOT
  }
}

resource "aws_cognito_user_pool_client" "onboard" {
  name         = "onboard"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  generate_secret = false

  # Second callback_url is the post-enrollment landing for the
  # /passkeys/add managed-login flow. Same pattern as the oauth2-proxy
  # client — /passkeys/add validates the redirect_uri param against
  # callback_urls and otherwise responds with "Invalid request".
  callback_urls = [
    "https://onboard.tnwks.us/callback",
    "https://onboard.tnwks.us/done",
  ]
  logout_urls = ["https://onboard.tnwks.us/"]

  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = ["openid", "email", "profile"]

  supported_identity_providers = ["COGNITO"]

  explicit_auth_flows = [
    "ALLOW_USER_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]

  access_token_validity  = 1
  id_token_validity      = 1
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # AWS does not return generate_secret, and a change of it replaces the client. After an
  # import the first plan would thus make a new client ID and secret (effort 0018).
  lifecycle {
    ignore_changes = [generate_secret]
  }
}

resource "terraform_data" "onboard_managed_login" {
  triggers_replace = [
    aws_cognito_user_pool.tnwks_auth.id,
    aws_cognito_user_pool_client.onboard.id,
    data.aws_region.current.name,
    local.cognito_mfa_role_arn,
  ]

  provisioner "local-exec" {
    when    = create
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${local.cognito_mfa_role_arn} \
        --role-session-name tfc-onboard-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      existing=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${data.aws_region.current.name} \
        --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
        --client-id ${aws_cognito_user_pool_client.onboard.id} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || existing=""
      if [ -z "$existing" ] || [ "$existing" = "None" ]; then
        aws cognito-idp create-managed-login-branding \
          --region ${data.aws_region.current.name} \
          --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
          --client-id ${aws_cognito_user_pool_client.onboard.id} \
          --use-cognito-provided-values
      fi
    EOT
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${self.triggers_replace[3]} \
        --role-session-name tfc-onboard-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      branding_id=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${self.triggers_replace[2]} \
        --user-pool-id ${self.triggers_replace[0]} \
        --client-id ${self.triggers_replace[1]} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || branding_id=""
      if [ -n "$branding_id" ] && [ "$branding_id" != "None" ]; then
        aws cognito-idp delete-managed-login-branding \
          --region ${self.triggers_replace[2]} \
          --user-pool-id ${self.triggers_replace[0]} \
          --managed-login-branding-id "$branding_id"
      fi
    EOT
  }
}

# Home Assistant logs users in itself via the hass-oidc-auth custom
# integration (auth_oidc), rather than sitting behind oauth2-proxy: HA's
# frontend and the companion apps need HA-issued tokens, which a proxy-level
# session can't provide. Public client (no secret) with PKCE, as the
# integration recommends. Group membership (cognito:groups) maps to HA roles:
# admins -> administrator, viewers -> user; anyone in neither is rejected.
resource "aws_cognito_user_pool_client" "home_assistant" {
  name         = "home-assistant"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  generate_secret = false

  # HA is reachable on both hosts (public through the Cloudflare tunnel, LAN
  # through nginx-internal) and hass-oidc-auth builds the callback from the
  # host the login started on, so both must be registered.
  callback_urls = [
    "https://hass.tnwks.us/auth/oidc/callback",
    "https://hass.internal.tnwks.us/auth/oidc/callback",
  ]

  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = ["openid", "email", "profile"]

  supported_identity_providers = ["COGNITO"]

  explicit_auth_flows = [
    "ALLOW_USER_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]

  # HA only reads the id_token once, at login, then issues its own refresh
  # token — so short Cognito lifetimes cost nothing.
  access_token_validity  = 1
  id_token_validity      = 1
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # AWS does not return generate_secret, and a change of it replaces the client. After an
  # import the first plan would thus make a new client ID and secret (effort 0018).
  lifecycle {
    ignore_changes = [generate_secret]
  }
}

resource "terraform_data" "home_assistant_managed_login" {
  triggers_replace = [
    aws_cognito_user_pool.tnwks_auth.id,
    aws_cognito_user_pool_client.home_assistant.id,
    data.aws_region.current.name,
    local.cognito_mfa_role_arn,
  ]

  provisioner "local-exec" {
    when    = create
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${local.cognito_mfa_role_arn} \
        --role-session-name tfc-home-assistant-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      existing=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${data.aws_region.current.name} \
        --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
        --client-id ${aws_cognito_user_pool_client.home_assistant.id} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || existing=""
      if [ -z "$existing" ] || [ "$existing" = "None" ]; then
        aws cognito-idp create-managed-login-branding \
          --region ${data.aws_region.current.name} \
          --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
          --client-id ${aws_cognito_user_pool_client.home_assistant.id} \
          --use-cognito-provided-values
      fi
    EOT
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${self.triggers_replace[3]} \
        --role-session-name tfc-home-assistant-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      branding_id=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${self.triggers_replace[2]} \
        --user-pool-id ${self.triggers_replace[0]} \
        --client-id ${self.triggers_replace[1]} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || branding_id=""
      if [ -n "$branding_id" ] && [ "$branding_id" != "None" ]; then
        aws cognito-idp delete-managed-login-branding \
          --region ${self.triggers_replace[2]} \
          --user-pool-id ${self.triggers_replace[0]} \
          --managed-login-branding-id "$branding_id"
      fi
    EOT
  }
}

# Mealie (recipes) logs users in itself with its built-in OIDC support rather
# than sitting behind oauth2-proxy: the Home Assistant Mealie integration and
# the mobile apps talk to Mealie's API with Mealie-issued tokens, which a
# proxy-level session would block. Mealie's OIDC flow runs in its backend, so
# this is a confidential client (with secret). cognito:groups maps to Mealie
# roles: admins -> admin, viewers -> user; anyone in neither is rejected.
resource "aws_cognito_user_pool_client" "mealie" {
  name         = "mealie"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  generate_secret = true

  # Mealie sends people back to <BASE_URL>/login after the IdP.
  callback_urls = [
    "https://recipes.tnwks.us/login",
  ]

  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = ["openid", "email", "profile"]

  supported_identity_providers = ["COGNITO"]

  explicit_auth_flows = [
    "ALLOW_USER_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]

  # Mealie reads the id_token once at login and then runs its own session.
  access_token_validity  = 1
  id_token_validity      = 1
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # AWS does not return generate_secret, and a change of it replaces the client. After an
  # import the first plan would thus make a new client ID and secret (effort 0018).
  lifecycle {
    ignore_changes = [generate_secret]
  }
}

resource "terraform_data" "mealie_managed_login" {
  triggers_replace = [
    aws_cognito_user_pool.tnwks_auth.id,
    aws_cognito_user_pool_client.mealie.id,
    data.aws_region.current.name,
    local.cognito_mfa_role_arn,
  ]

  provisioner "local-exec" {
    when    = create
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${local.cognito_mfa_role_arn} \
        --role-session-name tfc-mealie-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      existing=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${data.aws_region.current.name} \
        --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
        --client-id ${aws_cognito_user_pool_client.mealie.id} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || existing=""
      if [ -z "$existing" ] || [ "$existing" = "None" ]; then
        aws cognito-idp create-managed-login-branding \
          --region ${data.aws_region.current.name} \
          --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
          --client-id ${aws_cognito_user_pool_client.mealie.id} \
          --use-cognito-provided-values
      fi
    EOT
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${self.triggers_replace[3]} \
        --role-session-name tfc-mealie-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      branding_id=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${self.triggers_replace[2]} \
        --user-pool-id ${self.triggers_replace[0]} \
        --client-id ${self.triggers_replace[1]} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || branding_id=""
      if [ -n "$branding_id" ] && [ "$branding_id" != "None" ]; then
        aws cognito-idp delete-managed-login-branding \
          --region ${self.triggers_replace[2]} \
          --user-pool-id ${self.triggers_replace[0]} \
          --managed-login-branding-id "$branding_id"
      fi
    EOT
  }
}

# Immich (photos, the kitchen screensaver's photo store) logs users in itself
# with its built-in OAuth support, like Mealie: the mobile app and the Home
# Assistant slideshow use Immich-issued sessions and API keys, which a proxy
# session in front would block. The code exchange runs in Immich's backend,
# so this is a confidential client. Immich can't map cognito:groups to its
# roles, so it has auto-register off: only people with an Immich account
# (matched by email) get in, and admin rights are set in Immich.
resource "aws_cognito_user_pool_client" "immich" {
  name         = "immich"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  generate_secret = true

  # Web login (/auth/login), linking an account from the user settings page
  # (/user-settings), and the mobile app through Immich's https redirect
  # (Cognito can't take the app's app.immich:/// scheme).
  callback_urls = [
    "https://immich.internal.tnwks.us/auth/login",
    "https://immich.internal.tnwks.us/user-settings",
    "https://immich.internal.tnwks.us/api/oauth/mobile-redirect",
  ]

  # Immich's logout sends the browser to Cognito's /logout, which only
  # redirects to a registered logout_uri.
  logout_urls = [
    "https://immich.internal.tnwks.us/auth/login",
  ]

  allowed_oauth_flows                  = ["code"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes                 = ["openid", "email", "profile"]

  supported_identity_providers = ["COGNITO"]

  explicit_auth_flows = [
    "ALLOW_USER_AUTH",
    "ALLOW_REFRESH_TOKEN_AUTH",
  ]

  # Immich reads the id_token once at login and then runs its own session.
  access_token_validity  = 1
  id_token_validity      = 1
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # AWS does not return generate_secret, and a change of it replaces the client. After an
  # import the first plan would thus make a new client ID and secret (effort 0018).
  lifecycle {
    ignore_changes = [generate_secret]
  }
}

resource "terraform_data" "immich_managed_login" {
  triggers_replace = [
    aws_cognito_user_pool.tnwks_auth.id,
    aws_cognito_user_pool_client.immich.id,
    data.aws_region.current.name,
    local.cognito_mfa_role_arn,
  ]

  provisioner "local-exec" {
    when    = create
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${local.cognito_mfa_role_arn} \
        --role-session-name tfc-immich-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      existing=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${data.aws_region.current.name} \
        --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
        --client-id ${aws_cognito_user_pool_client.immich.id} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || existing=""
      if [ -z "$existing" ] || [ "$existing" = "None" ]; then
        aws cognito-idp create-managed-login-branding \
          --region ${data.aws_region.current.name} \
          --user-pool-id ${aws_cognito_user_pool.tnwks_auth.id} \
          --client-id ${aws_cognito_user_pool_client.immich.id} \
          --use-cognito-provided-values
      fi
    EOT
  }

  provisioner "local-exec" {
    when    = destroy
    command = <<-EOT
      set -eu
      creds=$(aws sts assume-role \
        --role-arn ${self.triggers_replace[3]} \
        --role-session-name tfc-immich-managed-login \
        --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' \
        --output text)
      export AWS_ACCESS_KEY_ID=$(echo "$creds" | cut -f1)
      export AWS_SECRET_ACCESS_KEY=$(echo "$creds" | cut -f2)
      export AWS_SESSION_TOKEN=$(echo "$creds" | cut -f3)
      branding_id=$(aws cognito-idp describe-managed-login-branding-by-client \
        --region ${self.triggers_replace[2]} \
        --user-pool-id ${self.triggers_replace[0]} \
        --client-id ${self.triggers_replace[1]} \
        --query 'ManagedLoginBranding.ManagedLoginBrandingId' \
        --output text 2>/dev/null) || branding_id=""
      if [ -n "$branding_id" ] && [ "$branding_id" != "None" ]; then
        aws cognito-idp delete-managed-login-branding \
          --region ${self.triggers_replace[2]} \
          --user-pool-id ${self.triggers_replace[0]} \
          --managed-login-branding-id "$branding_id"
      fi
    EOT
  }
}

resource "aws_cognito_user_pool_client" "agent_ori" {
  name         = "agent-ori"
  user_pool_id = aws_cognito_user_pool.tnwks_auth.id

  generate_secret = true

  allowed_oauth_flows                  = ["client_credentials"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_scopes = [
    "${aws_cognito_resource_server.tnwks_api.identifier}/read",
    "${aws_cognito_resource_server.tnwks_api.identifier}/write",
  ]

  supported_identity_providers = ["COGNITO"]

  access_token_validity = 24
  id_token_validity     = 24
  # Required field even though client_credentials doesn't issue refresh tokens.
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "hours"
    id_token      = "hours"
    refresh_token = "days"
  }

  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # AWS does not return generate_secret, and a change of it replaces the client. After an
  # import the first plan would thus make a new client ID and secret (effort 0018).
  lifecycle {
    ignore_changes = [generate_secret]
  }
}

resource "aws_cognito_user_pool_domain" "tnwks_auth" {
  domain          = "auth.tnwks.us"
  user_pool_id    = aws_cognito_user_pool.tnwks_auth.id
  certificate_arn = aws_acm_certificate.auth_tnwks_us.arn

  # version 2 = Managed Login (newer hosted UI, supports passkey enrollment
  # at /passkeys/add). version 1 = classic Hosted UI which doesn't have
  # the passkey endpoints — /passkeys/add returns "URL doesn't exist on the
  # authorization server" without this.
  managed_login_version = 2

  depends_on = [aws_acm_certificate_validation.auth_tnwks_us]
}
