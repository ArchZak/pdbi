# Preserve existing state addresses after splitting infrastructure by architecture node.

moved {
  from = aws_lambda_function.api
  to   = module.dead_letter_lambda.module.function.aws_lambda_function.this
}

moved {
  from = aws_cloudwatch_log_group.api
  to   = module.dead_letter_lambda.module.logs.aws_cloudwatch_log_group.this
}

moved {
  from = aws_iam_role.api
  to   = module.dead_letter_lambda.module.role.aws_iam_role.this
}

moved {
  from = aws_iam_role_policy.api
  to   = module.dead_letter_lambda.module.role.aws_iam_role_policy.inline[0]
}

moved {
  from = aws_lambda_event_source_mapping.dead
  to   = module.dead_letter_lambda.module.function.aws_lambda_event_source_mapping.queue
}

moved {
  from = aws_dynamodb_table.accounts
  to   = module.accounts_table.module.dynamodb.aws_dynamodb_table.accounts
}

moved {
  from = aws_security_group.lb
  to   = module.web_security_groups.module.vpc.aws_security_group.lb
}

moved {
  from = aws_security_group.link
  to   = module.web_security_groups.module.vpc.aws_security_group.link
}

moved {
  from = aws_security_group.tasks
  to   = module.web_security_groups.module.vpc.aws_security_group.tasks
}

moved {
  from = aws_vpc_security_group_egress_rule.https
  to   = module.web_security_groups.module.vpc.aws_vpc_security_group_egress_rule.https
}

moved {
  from = aws_vpc_security_group_egress_rule.lb
  to   = module.web_security_groups.module.vpc.aws_vpc_security_group_egress_rule.lb
}

moved {
  from = aws_vpc_security_group_egress_rule.link
  to   = module.web_security_groups.module.vpc.aws_vpc_security_group_egress_rule.link
}

moved {
  from = aws_vpc_security_group_ingress_rule.lb
  to   = module.web_security_groups.module.vpc.aws_vpc_security_group_ingress_rule.lb
}

moved {
  from = aws_vpc_security_group_ingress_rule.tasks
  to   = module.web_security_groups.module.vpc.aws_vpc_security_group_ingress_rule.tasks
}

moved {
  from = aws_lb.app
  to   = module.internal_load_balancer.module.elb.aws_lb.app
}

moved {
  from = aws_lb_target_group.app
  to   = module.internal_load_balancer.module.elb.aws_lb_target_group.app
}

moved {
  from = aws_lb_listener.app
  to   = module.internal_load_balancer.module.elb.aws_lb_listener.app
}

moved {
  from = aws_cognito_resource_server.app
  to   = module.browser_login.module.cognito.aws_cognito_resource_server.app
}

moved {
  from = aws_cognito_user_pool.users
  to   = module.browser_login.module.cognito.aws_cognito_user_pool.users
}

moved {
  from = aws_cognito_user_pool_client.browser
  to   = module.browser_login.module.cognito.aws_cognito_user_pool_client.browser
}

moved {
  from = aws_cognito_user_pool_domain.login
  to   = module.browser_login.module.cognito.aws_cognito_user_pool_domain.login
}

moved {
  from = aws_apigatewayv2_api.query
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_api.query
}

moved {
  from = aws_apigatewayv2_authorizer.user
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_authorizer.user
}

moved {
  from = aws_apigatewayv2_integration.api
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_integration.api
}

moved {
  from = aws_apigatewayv2_route.public
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_route.public
}

moved {
  from = aws_apigatewayv2_route.query
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_route.query
}

moved {
  from = aws_apigatewayv2_stage.default
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_stage.default
}

moved {
  from = aws_apigatewayv2_vpc_link.app
  to   = module.query_gateway.module.api_gateway.aws_apigatewayv2_vpc_link.app
}

moved {
  from = aws_ecs_cluster.app
  to   = module.frontend_ecs.module.ecs.aws_ecs_cluster.app
}

moved {
  from = aws_ecs_task_definition.web
  to   = module.frontend_ecs.module.ecs.aws_ecs_task_definition.web
}

moved {
  from = aws_ecs_service.web
  to   = module.frontend_ecs.module.ecs.aws_ecs_service.web
}

moved {
  from = aws_iam_role.execution
  to   = module.frontend_ecs.module.execution_role.aws_iam_role.this
}

moved {
  from = aws_iam_role.web
  to   = module.frontend_ecs.module.task_role.aws_iam_role.this
}

moved {
  from = aws_iam_role_policy.web
  to   = module.frontend_ecs.module.task_role.aws_iam_role_policy.inline[0]
}

moved {
  from = aws_iam_role_policy_attachment.execution
  to   = module.frontend_ecs.module.execution_role.aws_iam_role_policy_attachment.managed["arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"]
}

moved {
  from = aws_cloudwatch_log_group.web
  to   = module.frontend_ecs.module.logs.aws_cloudwatch_log_group.this
}

moved {
  from = module.frontend_cdn
  to   = module.browser_edge
}
