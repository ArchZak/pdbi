terraform {
  required_version = ">= 1.10"
  backend "s3" {
    region       = "us-east-1"
    use_lockfile = true
  }
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}
provider "aws" { region = "us-east-1" }

module "network" {
  source = "./network"
  name   = "pdbi-${var.environment}"
  cidr   = var.environment == "dev" ? "10.66.0.0/20" : "10.67.0.0/20"
}

module "pipeline" {
  source      = "../pipeline"
  name        = "pdbi-${var.environment}"
  image_uri   = var.image_uri
  alert_email = var.alert_email
  query_auth  = { vpc_id = module.network.vpc_id, subnet_ids = module.network.subnet_ids, invite_only = var.environment == "dev" }
}
