# Release jobs can roll out images and provision supported dev resources.
resource "aws_iam_role_policy" "release" {
  for_each = aws_iam_role.release
  role     = each.value.id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat([
    { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.state.arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [
      "${aws_s3_bucket.state.arn}/${each.key}/terraform.tfstate", "${aws_s3_bucket.state.arn}/${each.key}/terraform.tfstate.tflock"
    ] },
    { Effect = "Allow", Action = "s3:DeleteObject", Resource = "${aws_s3_bucket.state.arn}/${each.key}/terraform.tfstate.tflock" },
    { Effect = "Allow", Action = ["cloudfront:ListCachePolicies", "cloudfront:GetCachePolicy", "cloudfront:ListOriginRequestPolicies", "cloudfront:GetOriginRequestPolicy", "ec2:DescribeAvailabilityZones", "ecs:RegisterTaskDefinition", "ecs:DescribeTaskDefinition"], Resource = "*" },
    { Effect = "Allow", Action = ["ecs:DeregisterTaskDefinition", "ecs:ListTagsForResource", "ecs:TagResource"], Resource = "arn:aws:ecs:us-east-1:${local.account}:task-definition/pdbi-${each.key}-web:*" },
    { Effect = "Allow", Action = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive", "dynamodb:DescribeContinuousBackups", "dynamodb:ListTagsOfResource"], Resource = "arn:aws:dynamodb:us-east-1:${local.account}:table/pdbi-${each.key}-accounts" },
    { Effect = "Allow", Action = ["ecs:UpdateService", "ecs:DescribeServices"], Resource = "arn:aws:ecs:us-east-1:${local.account}:service/pdbi-${each.key}-web/pdbi-${each.key}-web" },
    { Effect = "Allow", Action = ["lambda:UpdateFunctionCode", "lambda:GetFunction", "lambda:GetFunctionConfiguration", "lambda:ListTags", "lambda:ListVersionsByFunction", "lambda:GetFunctionCodeSigningConfig", "lambda:GetFunctionConcurrency", "lambda:GetFunctionRecursionConfig"], Resource = [
      for suffix in ["ingest", "csv", "query-api"] : "arn:aws:lambda:us-east-1:${local.account}:function:pdbi-${each.key}-${suffix}"
    ] },
    { Effect = "Allow", Action = "iam:PassRole", Resource = [for suffix in ["web", "web-exec"] : "arn:aws:iam::${local.account}:role/pdbi-${each.key}-${suffix}"],
    Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } } },
    { Effect = "Allow", Action = "ssm:GetParameter", Resource = [
      "arn:aws:ssm:us-east-1:${local.account}:parameter/pdbi/${each.key}/alert-email",
      "arn:aws:ssm:us-east-1:${local.account}:parameter/pdbi/dev/verified-release"
    ] },
    { Effect = "Allow", Action = ["ecr:DescribeImages", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"], Resource = aws_ecr_repository.app.arn }
    ], each.key == "dev" ? [
    { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
    { Effect = "Allow", Action = ["cloudwatch:GetDashboard", "cloudwatch:PutDashboard", "cloudwatch:ListTagsForResource", "cloudwatch:TagResource"], Resource = "arn:aws:cloudwatch::${local.account}:dashboard/pdbi-dev" },
    { Effect = "Allow", Action = ["cloudwatch:DescribeAlarms", "cloudwatch:PutMetricAlarm", "cloudwatch:ListTagsForResource", "cloudwatch:TagResource"], Resource = "arn:aws:cloudwatch:us-east-1:${local.account}:alarm:pdbi-dev-alarm-*" },
    { Effect = "Allow", Action = ["sns:CreateTopic", "sns:GetTopicAttributes", "sns:ListTagsForResource", "sns:TagResource"], Resource = "arn:aws:sns:us-east-1:${local.account}:pdbi-dev-*" },
    { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage"], Resource = aws_ecr_repository.app.arn },
    { Effect = "Allow", Action = ["ssm:PutParameter"], Resource = "arn:aws:ssm:us-east-1:${local.account}:parameter/pdbi/dev/verified-release" }
    ] : [], each.key == "dev" ? [
    { Effect = "Allow", Action = "lambda:UpdateFunctionConfiguration", Resource = [
      for suffix in ["ingest", "csv", "query-api"] : "arn:aws:lambda:us-east-1:${local.account}:function:pdbi-dev-${suffix}"
    ] }
    ] : [], each.key == "dev" && var.dev_query_api_id != null ? [
    { Effect = "Allow", Action = "apigateway:POST", Resource = "arn:aws:apigateway:us-east-1::/apis/${var.dev_query_api_id}/routes" },
    { Effect = "Allow", Action = "apigateway:GET", Resource = "arn:aws:apigateway:us-east-1::/apis/${var.dev_query_api_id}/routes/*" }
  ] : []) })
}
