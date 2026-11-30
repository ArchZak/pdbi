resource "aws_apigatewayv2_api" "query" {
  name          = "${var.name}-query"
  protocol_type = "HTTP"
  dynamic "cors_configuration" {
    for_each = length(var.origins) == 0 ? [] : [var.origins]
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
    audience = [var.client_id]
    issuer   = var.issuer
  }
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.query.id
  integration_type       = "HTTP_PROXY"
  integration_method     = "ANY"
  integration_uri        = var.listener_arn
  connection_type        = "VPC_LINK"
  connection_id          = aws_apigatewayv2_vpc_link.app.id
  payload_format_version = "1.0"
  request_parameters     = { "overwrite:path" = "$request.path" }
}

resource "aws_apigatewayv2_route" "public" {
  for_each  = var.public_routes
  api_id    = aws_apigatewayv2_api.query.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_route" "query" {
  for_each             = var.private_routes
  api_id               = aws_apigatewayv2_api.query.id
  route_key            = each.key
  target               = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.user.id
  authorization_scopes = ["pdbi/${each.value}"]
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

resource "aws_apigatewayv2_vpc_link" "app" {
  name               = var.name
  security_group_ids = [var.link_group_id]
  subnet_ids         = var.subnet_ids
}
