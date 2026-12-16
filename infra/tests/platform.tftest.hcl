mock_provider "aws" {
  mock_data "aws_region" {
    defaults = { region = "us-east-1" }
  }
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
}
mock_provider "random" {}
mock_provider "tls" {}

run "private_two_zone_platform" {
  command = plan
  assert {
    condition     = length(module.network.config.cidrs) == 6
    error_message = "The platform must have six subnets."
  }
  assert {
    condition     = length(module.compute.instance_ids) == 5
    error_message = "The fixed cluster needs three Kubernetes VMs and two external DB VMs."
  }
  assert {
    condition     = module.network.config.primary_ip == "10.42.20.10" && module.network.config.replica_ip == "10.42.21.10"
    error_message = "Database primary and replica must use the separate DB subnet tiers."
  }
}
