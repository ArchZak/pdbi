module "queue" {
  source             = "../../modules/aws/sqs"
  name               = "${var.name}-ingest"
  retention_seconds  = null
  visibility_seconds = 5400
  redrive_policy     = jsonencode({ deadLetterTargetArn = var.dead_letter_arn, maxReceiveCount = 5 })
}
