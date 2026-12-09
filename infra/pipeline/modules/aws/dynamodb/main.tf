resource "aws_dynamodb_table" "accounts" {
  name         = var.name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "owner"
  range_key    = "sk"
  attribute {
    name = "owner"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  point_in_time_recovery {
    enabled = true
  }
  deletion_protection_enabled = true
}
