variable "user_limits" {
  description = "Maximum per-user operations in a rolling 60-second window."
  type        = object({ queries = number, reads = number, writes = number, polls = number })
  default     = { queries = 3, reads = 60, writes = 10, polls = 180 }
  validation {
    condition     = alltrue([for v in values(var.user_limits) : v >= 1 && v <= 10000 && v == floor(v)])
    error_message = "Each limit must be a positive integer up to 10000."
  }
}

variable "query_auth" {
  description = "Enable the ECS application in these private subnets. Optionally reuse an existing Cognito pool and public app client."
  type = object({
    vpc_id     = string
    subnet_ids = list(string)
    origins    = optional(list(string), [])
    issuer     = optional(string)
    audience   = optional(string)
    domain     = optional(string)
  })
  validation {
    condition = var.query_auth == null ? true : (
      length(distinct(var.query_auth.subnet_ids)) >= 2 &&
      (alltrue([for v in [var.query_auth.issuer, var.query_auth.audience, var.query_auth.domain] : v == null]) ||
    alltrue([for v in [var.query_auth.issuer, var.query_auth.audience, var.query_auth.domain] : v != null])))
    error_message = "Supply two private subnets in different AZs. Provide all or none of issuer, audience and domain."
  }
  default = null
}

module "query_api" {
  count      = var.query_auth == null ? 0 : 1
  source     = "./api"
  limits     = var.user_limits
  auth       = var.query_auth
  name       = var.name
  image      = var.image_uri
  bucket     = aws_s3_bucket.results.id
  bucket_arn = aws_s3_bucket.results.arn
  queues = {
    ingest = aws_sqs_queue.ingest.url
    csv    = aws_sqs_queue.exports.url
  }
  queue_arns = [aws_sqs_queue.ingest.arn, aws_sqs_queue.exports.arn]
  dead       = { ingest = aws_sqs_queue.ingest_dead.arn, csv = aws_sqs_queue.dead.arn }
}
output "query_api_url" { value = one(module.query_api[*].url) }
