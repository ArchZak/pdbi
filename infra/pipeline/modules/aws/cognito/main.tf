locals {
  managed   = var.issuer == null
  issuer    = local.managed ? "https://${aws_cognito_user_pool.users[0].endpoint}" : var.issuer
  client_id = local.managed ? aws_cognito_user_pool_client.browser[0].id : var.audience
  domain    = local.managed ? "https://${aws_cognito_user_pool_domain.login[0].domain}.auth.${data.aws_region.current.region}.amazoncognito.com" : var.domain
}

resource "aws_cognito_resource_server" "app" {
  count        = local.managed ? 1 : 0
  user_pool_id = aws_cognito_user_pool.users[0].id
  identifier   = "pdbi"
  name         = "pdbi"
  scope {
    scope_name        = "read"
    scope_description = "Read own account, history and results"
  }
  scope {
    scope_name        = "write"
    scope_description = "Manage own queries and history"
  }
}

resource "aws_cognito_user_pool" "users" {
  count                    = local.managed ? 1 : 0
  name                     = "${var.name}-researchers"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  deletion_protection      = "ACTIVE"
  admin_create_user_config {
    allow_admin_create_user_only = var.invite_only
  }
  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

resource "aws_cognito_user_pool_client" "browser" {
  count                                = local.managed ? 1 : 0
  name                                 = "${var.name}-browser"
  user_pool_id                         = aws_cognito_user_pool.users[0].id
  generate_secret                      = false
  supported_identity_providers         = ["COGNITO"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "pdbi/read", "pdbi/write"]
  callback_urls                        = ["${var.callback_url}/"]
  logout_urls                          = ["${var.callback_url}/"]
  depends_on                           = [aws_cognito_resource_server.app]
}

resource "aws_cognito_user_pool_domain" "login" {
  count        = local.managed ? 1 : 0
  domain       = "${var.name}-${data.aws_caller_identity.current.account_id}-${data.aws_region.current.region}"
  user_pool_id = aws_cognito_user_pool.users[0].id
}

resource "aws_cognito_user_group" "dev_testers" {
  count        = local.managed && var.invite_only ? 1 : 0
  name         = "pdbi-dev-testers"
  user_pool_id = aws_cognito_user_pool.users[0].id
  description  = "Named testers with access to the private dev workspace."
}
