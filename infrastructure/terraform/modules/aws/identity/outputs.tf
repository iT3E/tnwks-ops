## ---------------------------------------------------------------------------------------------------------------------
## OUTPUTS
## Read by the environment.
## ---------------------------------------------------------------------------------------------------------------------

output "seal_role_arn" {
  description = "The role that encrypts new SOPS files and decrypts none (seal_role.tf)."
  value       = aws_iam_role.sops_seal.arn
}
