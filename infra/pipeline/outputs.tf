output "result_bucket" {
  value = module.results_bucket.id
}

output "csv_queue_url" {
  value = module.export_queue.url
}

output "ingest_queue_url" {
  value = module.ingestion_queue.url
}

output "query_api_url" {
  value = one(module.query_api[*].url)
}

output "dashboard" { value = one(module.monitoring[*].dashboard) }

output "frontend_url" { value = one(module.query_api[*].frontend_url) }
