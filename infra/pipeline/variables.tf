variable "name" {
  type        = string
  description = "Environment-specific resource prefix, for example pdbi-dev."
}

variable "image_uri" {
  type        = string
  description = "Linux amd64 Lambda image in regional ECR, pinned by digest."
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "Supply an immutable ECR image URI with its SHA-256 digest."
  }
}

variable "user_limits" {
  description = "Maximum per-user operations in a rolling 60-second window."
  type        = object({ queries = number, reads = number, writes = number, polls = number, wizard = optional(number, 6) })
  default     = { queries = 3, reads = 60, writes = 10, polls = 180 }
  validation {
    condition     = alltrue([for v in values(var.user_limits) : v >= 1 && v <= 10000 && v == floor(v)])
    error_message = "Each limit must be a positive integer up to 10000."
  }
}

variable "query_auth" {
  description = "Enable the ECS application in these private subnets. Optionally reuse an existing Cognito pool and public app client."
  type = object({
    vpc_id      = string
    subnet_ids  = list(string)
    origins     = optional(list(string), [])
    issuer      = optional(string)
    audience    = optional(string)
    domain      = optional(string)
    invite_only = optional(bool, false)
  })
  validation {
    condition = var.query_auth == null ? true : (
      length(distinct(var.query_auth.subnet_ids)) >= 2 &&
      (!var.query_auth.invite_only || var.query_auth.issuer == null) &&
      (alltrue([for v in [var.query_auth.issuer, var.query_auth.audience, var.query_auth.domain] : v == null]) ||
    alltrue([for v in [var.query_auth.issuer, var.query_auth.audience, var.query_auth.domain] : v != null])))
    error_message = "Supply two private subnets in different AZs. Provide all or none of issuer, audience and domain. Invite-only access requires a managed pool."
  }
  default = null
}

variable "alert_email" {
  description = "Enable browser-stack monitoring and send alarms to this SNS subscriber."
  type        = string
  default     = null
}
