module "cognito" {
  source       = "../../modules/aws/cognito"
  name         = var.name
  issuer       = var.issuer
  audience     = var.audience
  domain       = var.domain
  callback_url = var.callback_url
  invite_only  = var.invite_only
}
