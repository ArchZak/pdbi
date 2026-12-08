module "export_dead_letter_queue" {
  source = "./components/export_dead_letter_queue"
  name   = var.name
}

module "ingestion_dead_letter_queue" {
  source = "./components/ingestion_dead_letter_queue"
  name   = var.name
}

module "export_queue" {
  source          = "./components/export_queue"
  name            = var.name
  dead_letter_arn = module.export_dead_letter_queue.arn
}

module "ingestion_queue" {
  source          = "./components/ingestion_queue"
  name            = var.name
  dead_letter_arn = module.ingestion_dead_letter_queue.arn
}

module "results_bucket" {
  source  = "./components/results_bucket"
  name    = var.name
  origins = var.query_auth == null ? [] : var.query_auth.origins
}

module "export_lambda" {
  source     = "./components/export_lambda"
  name       = var.name
  image_uri  = var.image_uri
  bucket     = module.results_bucket.id
  bucket_arn = module.results_bucket.arn
  queue_arn  = module.export_queue.arn
}

module "ingestion_lambda" {
  source     = "./components/ingestion_lambda"
  name       = var.name
  image_uri  = var.image_uri
  bucket     = module.results_bucket.id
  bucket_arn = module.results_bucket.arn
  queue_arn  = module.ingestion_queue.arn
  queue_url  = module.ingestion_queue.url
  notify     = var.query_auth == null ? null : { topic_arn = module.query_api[0].notify_topic_arn, app_url = module.query_api[0].url }
}

module "query_api" {
  count      = var.query_auth == null ? 0 : 1
  source     = "./api"
  limits     = var.user_limits
  auth       = var.query_auth
  name       = var.name
  image      = var.image_uri
  bucket     = module.results_bucket.id
  bucket_arn = module.results_bucket.arn
  queues = {
    ingest = module.ingestion_queue.url
    csv    = module.export_queue.url
  }
  queue_arns = [module.ingestion_queue.arn, module.export_queue.arn]
  dead       = { ingest = module.ingestion_dead_letter_queue.arn, csv = module.export_dead_letter_queue.arn }
}

module "monitoring" {
  count             = var.alert_email != null && var.query_auth != null ? 1 : 0
  source            = "./components/monitoring"
  name              = var.name
  email             = var.alert_email
  api_id            = module.query_api[0].api_id
  health_dimensions = module.query_api[0].health_dimensions
}
