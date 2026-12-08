module "cloudfront" {
  source        = "../../modules/aws/cloudfront"
  name          = "${var.name}-frontend"
  origin_domain = trimprefix(var.gateway_url, "https://")
  public_assets = ["/app.js", "/account.js", "/app.css"]
}
