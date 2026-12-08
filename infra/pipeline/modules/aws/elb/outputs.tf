output "listener_arn" {
  value = aws_lb_listener.app.arn
}

output "target_group_arn" {
  value      = aws_lb_target_group.app.arn
  depends_on = [aws_lb_listener_rule.edge]
}

output "health_dimensions" {
  value = { LoadBalancer = aws_lb.app.arn_suffix, TargetGroup = aws_lb_target_group.app.arn_suffix }
}
