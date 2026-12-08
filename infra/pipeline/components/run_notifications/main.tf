module "topic" {
  source = "../../modules/aws/sns"
  name   = "${var.name}-runs"
}