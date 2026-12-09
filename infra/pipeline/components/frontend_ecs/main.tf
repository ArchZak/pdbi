locals {
  pool_parts     = regex("^https://cognito-idp\\.([a-z0-9-]+)\\.amazonaws\\.com/([^/]+)$", var.issuer)
  user_pool_arn  = "arn:aws:cognito-idp:${local.pool_parts[0]}:${data.aws_caller_identity.current.account_id}:userpool/${local.pool_parts[1]}"
  wizard_profile = "arn:aws:bedrock:us-east-1:${data.aws_caller_identity.current.account_id}:inference-profile/us.amazon.nova-2-lite-v1:0"
}

module "logs" {
  source         = "../../modules/aws/cloudwatch_logs"
  name           = "/ecs/${var.name}-web"
  retention_days = 14
}

module "execution_role" {
  source           = "../../modules/aws/iam"
  name             = "${var.name}-web-exec"
  principal        = "ecs-tasks.amazonaws.com"
  use_inline       = false
  policy           = null
  managed_policies = ["arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"]
}

module "task_role" {
  source     = "../../modules/aws/iam"
  name       = "${var.name}-web"
  principal  = "ecs-tasks.amazonaws.com"
  use_inline = true
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = "bedrock:InvokeModel", Resource = local.wizard_profile },
    {
      Effect    = "Allow"
      Action    = "bedrock:InvokeModel"
      Resource  = "arn:aws:bedrock:us-*::foundation-model/amazon.nova-2-lite-v1:0"
      Condition = { StringEquals = { "bedrock:InferenceProfileArn" = local.wizard_profile } }
    },
    { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:BatchWriteItem"], Resource = var.table_arn },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = var.bucket_arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [for key in ["query.json", "csv-request.json"] : "${var.bucket_arn}/runs/*/${key}"] },
    { Effect = "Allow", Action = "s3:GetObject", Resource = [for fmt in ["csv", "parquet"] : "${var.bucket_arn}/runs/*/result.${fmt}"] },
    { Effect = "Allow", Action = "sqs:SendMessage", Resource = var.queue_arns },
    { Effect = "Allow", Action = "sns:Subscribe", Resource = var.notify_topic_arn },
    { Effect = "Allow", Action = ["sns:Unsubscribe", "sns:GetSubscriptionAttributes"], Resource = "${var.notify_topic_arn}:*" },
    { Effect = "Allow", Action = ["cognito-idp:AdminGetUser", "cognito-idp:AdminDeleteUser"], Resource = local.user_pool_arn },
    { Effect = "Allow", Action = "cloudwatch:PutMetricData", Resource = "*", Condition = { StringEquals = { "cloudwatch:namespace" = "PDBI" } }
    }
  ] })
  managed_policies = []
}

module "ecs" {
  source             = "../../modules/aws/ecs"
  subnet_ids         = var.subnet_ids
  security_group_id  = var.security_group_id
  target_group_arn   = var.target_group_arn
  name               = "${var.name}-web"
  task_role_arn      = module.task_role.arn
  execution_role_arn = module.execution_role.arn
  container_definitions = jsonencode([{
    name         = "web", image = var.image, essential = true,
    entryPoint   = ["/app/.pixi/envs/default/bin/gunicorn"],
    command      = ["--bind", "0.0.0.0:8080", "--threads", "4", "web_app:application"],
    portMappings = [{ containerPort = 8080, protocol = "tcp" }],
    environment = [for k, v in merge({
      RESULT_BUCKET       = var.bucket, INGEST_QUEUE_URL = var.queues.ingest, CSV_QUEUE_URL = var.queues.csv,
      ACCOUNT_TABLE       = var.table_name, COGNITO_DOMAIN = var.domain,
      COGNITO_ISSUER      = var.issuer, COGNITO_CLIENT_ID = var.client_id,
      PDBI_INVITE_ONLY    = tostring(var.invite_only),
      NOTIFY_TOPIC_ARN    = var.notify_topic_arn
      METRICS_ENVIRONMENT = var.name
    }, { for k, v in var.limits : "LIMIT_${upper(k)}" => tostring(v) }) : { name = k, value = v }],
    logConfiguration = { logDriver = "awslogs", options = {
      awslogs-group = module.logs.name, awslogs-region = data.aws_region.current.region, awslogs-stream-prefix = "web"
    } }
  }])
}
