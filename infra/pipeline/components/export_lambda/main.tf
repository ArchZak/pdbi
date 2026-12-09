module "logs" {
  source         = "../../modules/aws/cloudwatch_logs"
  name           = "/aws/lambda/${var.name}-csv"
  retention_days = 14
}

module "role" {
  source     = "../../modules/aws/iam"
  name       = "${var.name}-csv"
  principal  = "lambda.amazonaws.com"
  use_inline = true
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], Resource = var.queue_arn },
      { Effect = "Allow", Action = "s3:ListBucket", Resource = var.bucket_arn },
      { Effect = "Allow", Action = "s3:GetObject", Resource = ["${var.bucket_arn}/runs/*/result.parquet", "${var.bucket_arn}/runs/*/result.csv"] },
      { Effect = "Allow", Action = ["s3:PutObject", "s3:AbortMultipartUpload"], Resource = "${var.bucket_arn}/runs/*/result.csv" },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${module.logs.arn}:*" }
    ]
  })
  managed_policies = []
}

module "function" {
  source          = "../../modules/aws/lambda"
  name            = "${var.name}-csv"
  role_arn        = module.role.arn
  image_uri       = var.image_uri
  architectures   = ["x86_64"]
  memory_mb       = 2048
  timeout_seconds = 900
  storage_mb      = 10240
  command         = null
  environment     = { RESULT_BUCKET = var.bucket, METRICS_ENVIRONMENT = var.name }
  allow_recursion = false
  event_sources   = { work = var.queue_arn }
}
