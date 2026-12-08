locals {
  origin_header = { name = "X-Pdbi-Origin", value = random_password.origin.result }
}

resource "random_password" "origin" {
  length  = 48
  special = false
}

module "cloudfront" {
  source        = "../../modules/aws/cloudfront"
  name          = var.name
  origin_domain = trimprefix(var.gateway_url, "https://")
  origin_header = local.origin_header
  cached_paths  = ["/app.js", "/account.js", "/app.css"]
}