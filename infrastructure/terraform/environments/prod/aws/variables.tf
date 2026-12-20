variable "tfc_aws_dynamic_credentials" {
  # HCP Terraform sets this; nothing reads it. The default lets a plan
  # outside HCP (the move check to S3, then backend local) run without it.
  default     = null
  description = "Object containing AWS dynamic credentials configuration"
  type = object({
    default = object({
      shared_config_file = string
    })
    aliases = map(object({
      shared_config_file = string
    }))
  })
}
