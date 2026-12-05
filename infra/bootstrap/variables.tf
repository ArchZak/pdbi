variable "existing_oidc_provider_arn" {
  type        = string
  description = "GitHub Actions OIDC provider ARN when this account already has one."
  default     = null
}
