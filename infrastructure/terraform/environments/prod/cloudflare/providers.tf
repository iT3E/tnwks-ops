## ---------------------------------------------------------------------------------------------------------------------
## PROVIDERS
## Cloudflare credentials are sourced from credentials.sops.yaml through an
## ephemeral resource: Terraform reads them at each run and never writes them
## to state. Keep provider credentials out of secrets.sops.yaml, whose data
## source feeds resources and is saved in state.
## ---------------------------------------------------------------------------------------------------------------------

ephemeral "sops_file" "credentials" {
  source_file = "credentials.sops.yaml"
}

# The provider token of this root (tokens.tf): zone rights on its 4 zones only (effort 0018, rotation row 7, Q4).
provider "cloudflare" {
  api_token = ephemeral.sops_file.credentials.data["cloudflare_api_token"]
}

# The token editor (effort 0018, Q5 b): a token that can only edit API tokens, made once by hand from the Cloudflare
# template Create Additional Tokens and kept only under this key of credentials.sops.yaml, so it is in no state. It
# manages the tokens of tokens.tf and nothing else.
provider "cloudflare" {
  alias     = "token_editor"
  api_token = ephemeral.sops_file.credentials.data["cloudflare_token_editor"]
}
