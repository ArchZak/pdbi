variable "limits" { type = map(number) }
resource "aws_dynamodb_table" "accounts" {
  name         = "${var.name}-accounts"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "owner"
  range_key    = "sk"
  attribute {
    name = "owner"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
}

resource "aws_security_group" "link" {
  name_prefix = "${var.name}-link-"
  vpc_id      = var.auth.vpc_id
}
resource "aws_security_group" "lb" {
  name_prefix = "${var.name}-lb-"
  vpc_id      = var.auth.vpc_id
}
resource "aws_security_group" "tasks" {
  name_prefix = "${var.name}-tasks-"
  vpc_id      = var.auth.vpc_id
}
resource "aws_vpc_security_group_egress_rule" "link" {
  security_group_id            = aws_security_group.link.id
  referenced_security_group_id = aws_security_group.lb.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
}
resource "aws_vpc_security_group_ingress_rule" "lb" {
  security_group_id            = aws_security_group.lb.id
  referenced_security_group_id = aws_security_group.link.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
}
resource "aws_vpc_security_group_egress_rule" "lb" {
  security_group_id            = aws_security_group.lb.id
  referenced_security_group_id = aws_security_group.tasks.id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
}
resource "aws_vpc_security_group_ingress_rule" "tasks" {
  security_group_id            = aws_security_group.tasks.id
  referenced_security_group_id = aws_security_group.lb.id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
}
resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.tasks.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
resource "aws_apigatewayv2_vpc_link" "app" {
  name               = var.name
  security_group_ids = [aws_security_group.link.id]
  subnet_ids         = var.auth.subnet_ids
}
resource "aws_lb" "app" {
  internal           = true
  load_balancer_type = "application"
  subnets            = var.auth.subnet_ids
  security_groups    = [aws_security_group.lb.id]
}
resource "aws_lb_target_group" "app" {
  port        = 8080
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.auth.vpc_id
  health_check { path = "/health" }
}
resource "aws_lb_listener" "app" {
  load_balancer_arn = aws_lb.app.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
resource "aws_ecs_cluster" "app" { name = "${var.name}-web" }
locals {
  task_trust = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ecs-tasks.amazonaws.com" } }] })
}
resource "aws_iam_role" "execution" {
  name               = "${var.name}-web-exec"
  assume_role_policy = local.task_trust
}
resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}
resource "aws_iam_role" "web" {
  name               = "${var.name}-web"
  assume_role_policy = local.task_trust
}
resource "aws_iam_role_policy" "web" {
  role = aws_iam_role.web.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:DeleteItem"], Resource = aws_dynamodb_table.accounts.arn },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = var.bucket_arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [for key in ["query.json", "csv-request.json"] : "${var.bucket_arn}/runs/*/${key}"] },
    { Effect = "Allow", Action = "s3:GetObject", Resource = [for fmt in ["csv", "parquet"] : "${var.bucket_arn}/runs/*/result.${fmt}"] },
    { Effect = "Allow", Action = "sqs:SendMessage", Resource = var.queue_arns }
  ] })
}
resource "aws_cloudwatch_log_group" "web" {
  name              = "/ecs/${var.name}-web"
  retention_in_days = 14
}
resource "aws_ecs_task_definition" "web" {
  family                   = "${var.name}-web"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  task_role_arn            = aws_iam_role.web.arn
  execution_role_arn       = aws_iam_role.execution.arn
  container_definitions = jsonencode([{
    name         = "web", image = var.image, essential = true,
    entryPoint   = ["/app/.pixi/envs/default/bin/gunicorn"],
    command      = ["--bind", "0.0.0.0:8080", "--threads", "4", "web_app:application"],
    portMappings = [{ containerPort = 8080, protocol = "tcp" }],
    environment = [for k, v in merge({
      RESULT_BUCKET  = var.bucket, INGEST_QUEUE_URL = var.queues.ingest, CSV_QUEUE_URL = var.queues.csv,
      ACCOUNT_TABLE  = aws_dynamodb_table.accounts.name, COGNITO_DOMAIN = local.domain,
      COGNITO_ISSUER = local.issuer, COGNITO_CLIENT_ID = local.client_id
    }, { for k, v in var.limits : "LIMIT_${upper(k)}" => tostring(v) }) : { name = k, value = v }],
    logConfiguration = { logDriver = "awslogs", options = {
      awslogs-group = aws_cloudwatch_log_group.web.name, awslogs-region = data.aws_region.current.region, awslogs-stream-prefix = "web"
    } }
  }])
}
resource "aws_ecs_service" "web" {
  name            = "${var.name}-web"
  cluster         = aws_ecs_cluster.app.id
  task_definition = aws_ecs_task_definition.web.arn
  launch_type     = "FARGATE"
  desired_count   = 1
  network_configuration {
    subnets          = var.auth.subnet_ids
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = false
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "web"
    container_port   = 8080
  }
  depends_on = [aws_lb_listener.app, aws_iam_role_policy_attachment.execution, aws_iam_role_policy.web]
}
