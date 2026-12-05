mock_provider "aws" {
  mock_data "aws_availability_zones" { defaults = { names = ["us-east-1a", "us-east-1b"] } }
  mock_data "aws_region" { defaults = { region = "us-east-1" } }
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
}
variables {
  environment = "dev"
  image_uri   = "123456789012.dkr.ecr.us-east-1.amazonaws.com/pdbi@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  alert_email = "alerts@example.org"
}
run "dev" {
  command = plan
  assert {
    condition     = module.pipeline.dashboard == "pdbi-dev"
    error_message = "Dev must have its own dashboard."
  }
}
run "prod" {
  command = plan
  variables { environment = "prod" }
  assert {
    condition     = module.pipeline.dashboard == "pdbi-prod"
    error_message = "Prod must have its own dashboard."
  }
}
