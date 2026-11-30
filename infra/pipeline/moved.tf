# Preserve existing state addresses after splitting infrastructure by architecture node.

moved {
  from = aws_sqs_queue.dead
  to   = module.export_dead_letter_queue.module.queue.aws_sqs_queue.this
}

moved {
  from = aws_sqs_queue.ingest_dead
  to   = module.ingestion_dead_letter_queue.module.queue.aws_sqs_queue.this
}

moved {
  from = aws_sqs_queue.exports
  to   = module.export_queue.module.queue.aws_sqs_queue.this
}

moved {
  from = aws_sqs_queue.ingest
  to   = module.ingestion_queue.module.queue.aws_sqs_queue.this
}

moved {
  from = aws_s3_bucket.results
  to   = module.results_bucket.module.bucket.aws_s3_bucket.results
}

moved {
  from = aws_s3_bucket_public_access_block.results
  to   = module.results_bucket.module.bucket.aws_s3_bucket_public_access_block.results
}

moved {
  from = aws_s3_bucket_lifecycle_configuration.results
  to   = module.results_bucket.module.bucket.aws_s3_bucket_lifecycle_configuration.results
}

moved {
  from = aws_lambda_function.worker
  to   = module.export_lambda.module.function.aws_lambda_function.this
}

moved {
  from = aws_cloudwatch_log_group.worker
  to   = module.export_lambda.module.logs.aws_cloudwatch_log_group.this
}

moved {
  from = aws_iam_role.worker
  to   = module.export_lambda.module.role.aws_iam_role.this
}

moved {
  from = aws_iam_role_policy.worker
  to   = module.export_lambda.module.role.aws_iam_role_policy.inline[0]
}

moved {
  from = aws_lambda_event_source_mapping.exports
  to   = module.export_lambda.module.function.aws_lambda_event_source_mapping.queue["work"]
}

moved {
  from = aws_lambda_function.ingest
  to   = module.ingestion_lambda.module.function.aws_lambda_function.this
}

moved {
  from = aws_cloudwatch_log_group.ingest
  to   = module.ingestion_lambda.module.logs.aws_cloudwatch_log_group.this
}

moved {
  from = aws_iam_role.ingest
  to   = module.ingestion_lambda.module.role.aws_iam_role.this
}

moved {
  from = aws_iam_role_policy.ingest
  to   = module.ingestion_lambda.module.role.aws_iam_role_policy.inline[0]
}

moved {
  from = aws_lambda_function_recursion_config.ingest
  to   = module.ingestion_lambda.module.function.aws_lambda_function_recursion_config.allow[0]
}

moved {
  from = aws_lambda_event_source_mapping.ingest
  to   = module.ingestion_lambda.module.function.aws_lambda_event_source_mapping.queue["work"]
}

moved {
  from = module.query_api[0].aws_s3_bucket_cors_configuration.download[0]
  to   = module.results_bucket.module.bucket.aws_s3_bucket_cors_configuration.download[0]
}
