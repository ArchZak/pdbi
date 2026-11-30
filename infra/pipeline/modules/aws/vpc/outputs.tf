output "link_id" {
  value = aws_security_group.link.id
}

output "lb_id" {
  value = aws_security_group.lb.id
}

output "tasks_id" {
  value = aws_security_group.tasks.id
}
