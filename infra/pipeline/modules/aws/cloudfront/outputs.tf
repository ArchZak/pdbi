output "url" {
  value = "https://${aws_cloudfront_distribution.app.domain_name}"
}

output "id" { value = aws_cloudfront_distribution.app.id }