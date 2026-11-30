module "bucket" {
  source        = "../../modules/aws/s3"
  bucket_prefix = "${var.name}-results-"
  origins       = var.origins
}
