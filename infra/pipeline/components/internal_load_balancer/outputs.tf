output "listener_arn" {
  value = module.elb.listener_arn
}

output "target_group_arn" {
  value = module.elb.target_group_arn
}

output "health_dimensions" { value = module.elb.health_dimensions }
