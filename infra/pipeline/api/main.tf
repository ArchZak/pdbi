module "dead_letter_lambda" {
  source     = "../components/dead_letter_lambda"
  name       = var.name
  image      = var.image
  bucket     = var.bucket
  bucket_arn = var.bucket_arn
  queues     = var.queues
  dead       = var.dead
  notify     = { topic_arn = module.run_notifications.topic_arn, app_url = module.browser_edge.url }
}

module "run_notifications" {
  source = "../components/run_notifications"
  name   = var.name
}


module "accounts_table" {
  source = "../components/accounts_table"
  name   = var.name
}

module "web_security_groups" {
  source = "../components/web_security_groups"
  name   = var.name
  vpc_id = var.auth.vpc_id
}

module "internal_load_balancer" {
  source            = "../components/internal_load_balancer"
  vpc_id            = var.auth.vpc_id
  subnet_ids        = var.auth.subnet_ids
  security_group_id = module.web_security_groups.lb_id
  origin_header     = module.browser_edge.origin_header
}

module "browser_login" {
  source       = "../components/browser_login"
  name         = var.name
  issuer       = var.auth.issuer
  audience     = var.auth.audience
  domain       = var.auth.domain
  callback_url = module.browser_edge.url
  invite_only  = var.auth.invite_only
}

module "query_gateway" {
  source        = "../components/query_gateway"
  name          = var.name
  origins       = var.auth.origins
  subnet_ids    = var.auth.subnet_ids
  link_group_id = module.web_security_groups.link_id
  listener_arn  = module.internal_load_balancer.listener_arn
  client_id     = module.browser_login.client_id
  issuer        = module.browser_login.issuer
}

module "frontend_ecs" {
  source            = "../components/frontend_ecs"
  name              = var.name
  image             = var.image
  bucket            = var.bucket
  bucket_arn        = var.bucket_arn
  queues            = var.queues
  queue_arns        = var.queue_arns
  limits            = var.limits
  table_name        = module.accounts_table.name
  table_arn         = module.accounts_table.arn
  security_group_id = module.web_security_groups.tasks_id
  subnet_ids        = var.auth.subnet_ids
  target_group_arn  = module.internal_load_balancer.target_group_arn
  domain            = module.browser_login.domain
  issuer            = module.browser_login.issuer
  client_id         = module.browser_login.client_id
  invite_only       = var.auth.invite_only
  notify_topic_arn  = module.run_notifications.topic_arn
}

module "browser_edge" {
  source      = "../components/browser_edge"
  name        = var.name
  gateway_url = module.query_gateway.url
}
