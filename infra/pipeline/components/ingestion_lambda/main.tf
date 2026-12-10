module "logs" {
  source         = "../../modules/aws/cloudwatch_logs"
  name           = "/aws/lambda/${var.name}-ingest"
  retention_days = 14
}

module "role" {
  source     = "../../modules/aws/iam"
  name       = "${var.name}-ingest"
  principal  = "lambda.amazonaws.com"
  use_inline = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:SendMessage"], Resource = var.queue_arn },
      { Effect = "Allow", Action = "s3:ListBucket", Resource = var.bucket_arn },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${var.bucket_arn}/runs/*/query.json", "${var.bucket_arn}/runs/*/parts/*", "${var.bucket_arn}/runs/*/result.parquet", "${var.bucket_arn}/runs/*/partial/*.parquet"] },
      { Effect = "Allow", Action = "s3:AbortMultipartUpload", Resource = ["${var.bucket_arn}/runs/*/result.parquet", "${var.bucket_arn}/runs/*/partial/*.parquet"] },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${module.logs.arn}:*" }
      ], var.notify == null ? [] : [
      { Effect = "Allow", Action = "sns:Publish", Resource = var.notify.topic_arn }
    ])
  })
  managed_policies = []
}

module "function" {
  source          = "../../modules/aws/lambda"
  name            = "${var.name}-ingest"
  role_arn        = module.role.arn
  image_uri       = var.image_uri
  architectures   = ["x86_64"]
  memory_mb       = 2048
  timeout_seconds = 900
  storage_mb      = 10240
  command         = ["cloud_ingest.handler"]
  environment = merge({ RESULT_BUCKET = var.bucket, INGEST_QUEUE_URL = var.queue_url, METRICS_ENVIRONMENT = var.name },
  var.notify == null ? {} : { NOTIFY_TOPIC_ARN = var.notify.topic_arn, APP_URL = var.notify.app_url })
  allow_recursion = true
  event_sources   = { work = var.queue_arn }
}
