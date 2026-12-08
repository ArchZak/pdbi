output "url" {
  value = module.query_gateway.url
}

output "api_id" { value = module.query_gateway.id }
output "health_dimensions" { value = module.internal_load_balancer.health_dimensions }

output "frontend_url" { value = module.browser_edge.url }
output "notify_topic_arn" { value = module.run_notifications.topic_arn }
