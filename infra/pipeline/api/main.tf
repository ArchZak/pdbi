variable "auth" {
  type = object({ issuer = string, audience = string, domain = string, origins = list(string), vpc_id = string, subnet_ids = list(string) })
}
variable "name" { type = string }
variable "image" { type = string }
variable "bucket" { type = string }
variable "bucket_arn" { type = string }
variable "queues" { type = map(string) }
variable "queue_arns" { type = list(string) }
variable "dead" { type = map(string) }

resource "aws_apigatewayv2_api" "query" {
  name          = "${var.name}-query"
  protocol_type = "HTTP"
  dynamic "cors_configuration" {
    for_each = length(var.auth.origins) == 0 ? [] : [var.auth.origins]
    content {
      allow_origins  = cors_configuration.value
      allow_methods  = ["POST", "GET", "DELETE", "OPTIONS"]
      allow_headers  = ["authorization", "content-type", "idempotency-key"]
      expose_headers = ["Retry-After"]
    }
  }
}

resource "aws_apigatewayv2_authorizer" "user" {
  api_id           = aws_apigatewayv2_api.query.id
  name             = "cognito"
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [local.client_id]
    issuer   = local.issuer
  }
}
resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.name}-query-api"
  retention_in_days = 14
}
resource "aws_iam_role" "api" {
  name = "${var.name}-query-api"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" }
  }] })
}
resource "aws_iam_role_policy" "api" {
  role = aws_iam_role.api.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.api.arn}:*" },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = var.bucket_arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [for key in ["query.json", "csv-request.json"] : "${var.bucket_arn}/runs/*/${key}"] },
    { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:GetQueueAttributes", "sqs:DeleteMessage"], Resource = values(var.dead) }
  ] })
}
resource "aws_lambda_function" "api" {
  function_name = "${var.name}-query-api"
  package_type  = "Image"
  role          = aws_iam_role.api.arn
  image_uri     = var.image
  timeout       = 25
  memory_size   = 1024
  image_config { command = ["query_api.entrypoint"] }
  environment {
    variables = { RESULT_BUCKET = var.bucket, INGEST_QUEUE_URL = var.queues.ingest, CSV_QUEUE_URL = var.queues.csv, CSV_DLQ_ARN = var.dead.csv }
  }
  depends_on = [aws_iam_role_policy.api]
}
resource "aws_lambda_event_source_mapping" "dead" {
  for_each                = var.dead
  event_source_arn        = each.value
  function_name           = aws_lambda_function.api.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
}
resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.query.id
  integration_type       = "HTTP_PROXY"
  integration_method     = "ANY"
  integration_uri        = aws_lb_listener.app.arn
  connection_type        = "VPC_LINK"
  connection_id          = aws_apigatewayv2_vpc_link.app.id
  payload_format_version = "1.0"
  request_parameters     = { "overwrite:path" = "$request.path" }
}
locals {
  private_routes = {
    "GET /api/account"                  = "read", "GET /api/history" = "read",
    "DELETE /api/history/{run_id}"      = "write", "POST /api/wizard/draft" = "write",
    "POST /api/query/validate"          = "write", "POST /api/query" = "write",
    "GET /api/query/{run_id}"           = "read", "POST /api/query/{run_id}/resume" = "write",
    "POST /api/query/{run_id}/download" = "write", "GET /api/query/{run_id}/download" = "read"
  }
}
resource "aws_apigatewayv2_route" "query" {
  for_each             = local.private_routes
  api_id               = aws_apigatewayv2_api.query.id
  route_key            = each.key
  target               = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.user.id
  authorization_scopes = ["pdbi/${each.value}"]
}
resource "aws_apigatewayv2_route" "public" {
  for_each  = toset(["GET /", "GET /app.js", "GET /account.js", "GET /app.css", "GET /session-config"])
  api_id    = aws_apigatewayv2_api.query.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}
resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.query.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_rate_limit  = 100
    throttling_burst_limit = 200
  }
}
output "url" { value = aws_apigatewayv2_api.query.api_endpoint }

resource "aws_s3_bucket_cors_configuration" "download" {
  count  = length(var.auth.origins) > 0 ? 1 : 0
  bucket = var.bucket
  cors_rule {
    allowed_methods = ["GET", "HEAD"]
    allowed_origins = var.auth.origins
  }
}
