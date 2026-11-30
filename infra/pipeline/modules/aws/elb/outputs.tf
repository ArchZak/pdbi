output "listener_arn" {
  value = aws_lb_listener.app.arn
}

output "target_group_arn" {
  value      = aws_lb_target_group.app.arn
  depends_on = [aws_lb_listener.app]
}
