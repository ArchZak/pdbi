output "url" { value = module.cloudfront.url }

output "distribution_id" { value = module.cloudfront.id }

output "origin_header" {
  value     = local.origin_header
  sensitive = true
}