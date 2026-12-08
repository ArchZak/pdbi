output "url" {
  value = module.browser_edge.url
}

output "api_id" { value = module.query_gateway.id }
output "health_dimensions" { value = module.internal_load_balancer.health_dimensions }
