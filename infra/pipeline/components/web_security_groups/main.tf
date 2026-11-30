module "vpc" {
  source = "../../modules/aws/vpc"
  name   = var.name
  vpc_id = var.vpc_id
}
