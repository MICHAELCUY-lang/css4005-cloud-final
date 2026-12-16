terraform {
  required_version = ">= 1.9, < 2.0"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.7" }
    tls    = { source = "hashicorp/tls", version = "~> 4.0" }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}
variable "instance_profile" {
  type    = string
  default = "LabInstanceProfile"
}
variable "app_owner" {
  type    = string
  default = "MICHAEL BRYAN MANDEY (S26078853)"
}
variable "notification_email" {
  type    = string
  default = ""
}
variable "node_instance_type" {
  type    = string
  default = "t3.small"
}
variable "server_instance_type" {
  type    = string
  default = "t3.medium"
}
variable "db_instance_type" {
  type    = string
  default = "t3.micro"
}

locals {
  project = jsondecode(file("${path.module}/../config/project.json"))
  prefix  = local.project.resource_prefix
}
resource "terraform_data" "configuration_guard" {
  input = local.project
  lifecycle {
    precondition {
      condition     = local.project.db_engine == "postgresql" && local.project.cluster == "k3s-fixed-3-nodes" && local.project.clickhouse_required == "no"
      error_message = "This build implements PostgreSQL and fixed three-node k3s without ClickHouse. Implement the matching bootstrap before changing these fields."
    }
  }
}
provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = local.prefix, ManagedBy = "Terraform", Course = "CSS4005" }
  }
}
data "aws_availability_zones" "available" { state = "available" }
data "aws_caller_identity" "current" {}
data "aws_ssm_parameter" "ubuntu" {
  name = "/aws/service/canonical/ubuntu/server/22.04/stable/current/amd64/hvm/ebs-gp2/ami-id"
}
module "network" {
  source = "./modules/network"
  prefix = local.prefix
  cidr   = local.project.vpc_cidr
  zones  = slice(data.aws_availability_zones.available.names, 0, 2)
}
module "storage" {
  source         = "./modules/storage"
  prefix         = local.prefix
  account_id     = data.aws_caller_identity.current.account_id
  retention_days = local.project.backup_retention_days
}
module "secrets" {
  source     = "./modules/secrets"
  prefix     = local.prefix
  min_length = local.project.password_min_length
}
module "compute" {
  source               = "./modules/compute"
  prefix               = local.prefix
  region               = var.region
  network              = module.network.config
  ami                  = nonsensitive(data.aws_ssm_parameter.ubuntu.value)
  instance_profile     = var.instance_profile
  node_instance_type   = var.node_instance_type
  server_instance_type = var.server_instance_type
  db_instance_type     = var.db_instance_type
  files_bucket         = module.storage.files_bucket
  backup_bucket        = module.storage.backup_bucket
  project              = local.project
  app_owner            = var.app_owner
  depends_on           = [module.secrets]
}
module "monitoring" {
  source             = "./modules/monitoring"
  prefix             = local.prefix
  region             = var.region
  instance_ids       = module.compute.instance_ids
  lb_suffix          = module.compute.lb_suffix
  target_suffix      = module.compute.target_suffix
  cpu_threshold      = local.project.alert_cpu_pct
  errors_threshold   = local.project.alert_5xx_per_min
  notification_email = var.notification_email
}
output "platform" {
  value = {
    region        = var.region
    prefix        = local.prefix
    url           = "https://${module.compute.lb_dns}"
    server_id     = module.compute.server_id
    primary_id    = module.compute.primary_id
    replica_id    = module.compute.replica_id
    primary_ip    = module.network.config.primary_ip
    replica_ip    = module.network.config.replica_ip
    files_bucket  = module.storage.files_bucket
    backup_bucket = module.storage.backup_bucket
    registry      = module.storage.registry
    instances     = module.compute.instance_ids
  }
}
