locals {
  private_routes = {
    "GET /api/account"                  = "read"
    "DELETE /api/account"               = "write"
    "GET /api/history"                  = "read",
    "DELETE /api/history/{run_id}"      = "write"
    "POST /api/wizard/draft"            = "write",
    "POST /api/query/validate"          = "write"
    "POST /api/query"                   = "write",
    "GET /api/query/{run_id}"           = "read"
    "POST /api/query/{run_id}/resume"   = "write",
    "POST /api/query/{run_id}/stop"     = "write",
    "POST /api/query/{run_id}/download" = "write"
    "GET /api/query/{run_id}/download"  = "read"
    "GET /api/notifications"            = "read"
    "POST /api/notifications"           = "write"
    "DELETE /api/notifications"         = "write"
  }
}

module "api_gateway" {
  source         = "../../modules/aws/api_gateway"
  name           = var.name
  origins        = var.origins
  subnet_ids     = var.subnet_ids
  link_group_id  = var.link_group_id
  listener_arn   = var.listener_arn
  client_id      = var.client_id
  issuer         = var.issuer
  private_routes = local.private_routes
  public_routes  = toset(["GET /", "GET /app.js", "GET /account.js", "GET /app.css", "GET /session-config"])
}
