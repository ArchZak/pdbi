resource "aws_lambda_function" "this" {
  function_name = var.name
  package_type  = "Image"
  role          = var.role_arn
  image_uri     = var.image_uri
  architectures = var.architectures
  memory_size   = var.memory_mb
  timeout       = var.timeout_seconds
  dynamic "ephemeral_storage" {
    for_each = var.storage_mb == null ? [] : [var.storage_mb]
    content { size = ephemeral_storage.value }
  }
  dynamic "image_config" {
    for_each = var.command == null ? [] : [var.command]
    content { command = image_config.value }
  }
  environment { variables = var.environment }
}
resource "aws_lambda_function_recursion_config" "allow" {
  count          = var.allow_recursion ? 1 : 0
  function_name  = aws_lambda_function.this.function_name
  recursive_loop = "Allow"
}
resource "aws_lambda_event_source_mapping" "queue" {
  for_each                = var.event_sources
  event_source_arn        = each.value
  function_name           = aws_lambda_function.this.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  depends_on              = [aws_lambda_function_recursion_config.allow]
}
