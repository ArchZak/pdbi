output "url" {
  value = aws_apigatewayv2_api.query.api_endpoint
}

output "id" { value = aws_apigatewayv2_api.query.id }
