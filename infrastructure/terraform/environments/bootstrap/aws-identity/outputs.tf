## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## Contract C3 of effort 0012.
## ---------------------------------------------------------------------------------------------------------------------

output "seal_role_arn" {
  description = "The role that encrypts new SOPS files and decrypts none."
  value       = module.identity.seal_role_arn
}
