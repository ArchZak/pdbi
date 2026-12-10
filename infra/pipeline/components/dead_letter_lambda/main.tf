module "logs" {
  source         = "../../modules/aws/cloudwatch_logs"
  name           = "/aws/lambda/${var.name}-query-api"
  retention_days = 14
}

module "role" {
  source     = "../../modules/aws/iam"
  name       = "${var.name}-query-api"
  principal  = "lambda.amazonaws.com"
  use_inline = true
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${module.logs.arn}:*" },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = var.bucket_arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [for key in ["query.json", "csv-request.json", "partial/*.json"] : "${var.bucket_arn}/runs/*/${key}"] },
    { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:GetQueueAttributes", "sqs:DeleteMessage"], Resource = values(var.dead) },
    { Effect = "Allow", Action = "sns:Publish", Resource = var.notify.topic_arn }
  ] })
  managed_policies = []
}

module "function" {
  source          = "../../modules/aws/lambda"
  name            = "${var.name}-query-api"
  role_arn        = module.role.arn
  image_uri       = var.image
  architectures   = null
  memory_mb       = 1024
  timeout_seconds = 25
  storage_mb      = null
  command         = ["query_api.entrypoint"]
  environment     = { RESULT_BUCKET = var.bucket, INGEST_QUEUE_URL = var.queues.ingest, CSV_QUEUE_URL = var.queues.csv, CSV_DLQ_ARN = var.dead.csv, NOTIFY_TOPIC_ARN = var.notify.topic_arn, APP_URL = var.notify.app_url }
  allow_recursion = false
  event_sources   = var.dead
}
