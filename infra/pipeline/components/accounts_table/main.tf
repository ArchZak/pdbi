module "dynamodb" {
  source = "../../modules/aws/dynamodb"
  name   = "${var.name}-accounts"
}
