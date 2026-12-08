module "elb" {
  source            = "../../modules/aws/elb"
  vpc_id            = var.vpc_id
  subnet_ids        = var.subnet_ids
  security_group_id = var.security_group_id
  origin_header     = var.origin_header
}
