variable "existing_oidc_provider_arn" {
  type        = string
  description = "GitHub Actions OIDC provider ARN when this account already has one."
  default     = null
}

variable "dev_query_api_id" {
  type        = string
  default     = null
  description = "Existing dev HTTP API ID, used to scope CI route creation."
}
