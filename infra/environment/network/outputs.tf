output "vpc_id" { value = aws_vpc.app.id }
output "subnet_ids" {
  value      = aws_subnet.private[*].id
  depends_on = [aws_route_table_association.private]
}
