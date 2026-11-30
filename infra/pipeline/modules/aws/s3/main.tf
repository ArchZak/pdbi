resource "aws_s3_bucket" "results" {
  bucket_prefix = var.bucket_prefix
}

resource "aws_s3_bucket_public_access_block" "results" {
  bucket                  = aws_s3_bucket.results.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    id     = "abort-abandoned-multipart-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_cors_configuration" "download" {
  count  = length(var.origins) > 0 ? 1 : 0
  bucket = aws_s3_bucket.results.id
  cors_rule {
    allowed_methods = ["GET", "HEAD"]
    allowed_origins = var.origins
  }
}
