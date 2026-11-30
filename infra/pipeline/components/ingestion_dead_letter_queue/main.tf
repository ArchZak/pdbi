module "queue" {
  source             = "../../modules/aws/sqs"
  name               = "${var.name}-ingest-dead"
  retention_seconds  = 1209600
  visibility_seconds = null
  redrive_policy     = null
}
