variable "prefix" { type = string }
variable "cidr" { type = string }
variable "zones" { type = list(string) }

locals {
  tiers = {
    public_a = { zone = var.zones[0], cidr = cidrsubnet(var.cidr, 8, 0), public = true }
    public_b = { zone = var.zones[1], cidr = cidrsubnet(var.cidr, 8, 1), public = true }
    app_a    = { zone = var.zones[0], cidr = cidrsubnet(var.cidr, 8, 10), public = false }
    app_b    = { zone = var.zones[1], cidr = cidrsubnet(var.cidr, 8, 11), public = false }
    db_a     = { zone = var.zones[0], cidr = cidrsubnet(var.cidr, 8, 20), public = false }
    db_b     = { zone = var.zones[1], cidr = cidrsubnet(var.cidr, 8, 21), public = false }
  }
}
resource "aws_vpc" "this" {
  cidr_block           = var.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.prefix}-vpc" }
}
resource "aws_subnet" "tier" {
  for_each                = local.tiers
  vpc_id                  = aws_vpc.this.id
  cidr_block              = each.value.cidr
  availability_zone       = each.value.zone
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.prefix}-${each.key}" }
}
resource "aws_internet_gateway" "this" { vpc_id = aws_vpc.this.id }
resource "aws_eip" "nat" { domain = "vpc" }
resource "aws_nat_gateway" "this" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.tier["public_a"].id
  depends_on    = [aws_internet_gateway.this]
}
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
}
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.this.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.this.id
  }
}
resource "aws_route_table_association" "tier" {
  for_each       = local.tiers
  subnet_id      = aws_subnet.tier[each.key].id
  route_table_id = each.value.public ? aws_route_table.public.id : aws_route_table.private.id
}
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${split("-", var.zones[0])[0]}-${split("-", var.zones[0])[1]}-${substr(split("-", var.zones[0])[2], 0, 1)}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}
resource "aws_security_group" "lb" {
  name_prefix = "${var.prefix}-lb-"
  description = "Internet HTTP redirect and HTTPS to ALB only"
  vpc_id      = aws_vpc.this.id
}
resource "aws_security_group" "app" {
  name_prefix = "${var.prefix}-app-"
  description = "ALB to Traefik; private Kubernetes node communication"
  vpc_id      = aws_vpc.this.id
}
resource "aws_security_group" "db" {
  name_prefix = "${var.prefix}-db-"
  description = "PostgreSQL from app tier and DB replication only"
  vpc_id      = aws_vpc.this.id
}
resource "aws_vpc_security_group_ingress_rule" "internet" {
  for_each          = toset(["80", "443"])
  security_group_id = aws_security_group.lb.id
  ip_protocol       = "tcp"
  from_port         = tonumber(each.value)
  to_port           = tonumber(each.value)
  cidr_ipv4         = "0.0.0.0/0"
}
resource "aws_vpc_security_group_ingress_rule" "lb_app" {
  security_group_id            = aws_security_group.app.id
  referenced_security_group_id = aws_security_group.lb.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
}
resource "aws_vpc_security_group_ingress_rule" "cluster_tcp" {
  for_each                     = toset(["6443", "10250", "9100"])
  security_group_id            = aws_security_group.app.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.value)
  to_port                      = tonumber(each.value)
}
resource "aws_vpc_security_group_ingress_rule" "cluster_udp" {
  security_group_id            = aws_security_group.app.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "udp"
  from_port                    = 8472
  to_port                      = 8472
}
resource "aws_vpc_security_group_ingress_rule" "app_db" {
  security_group_id            = aws_security_group.db.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}
resource "aws_vpc_security_group_ingress_rule" "replication" {
  security_group_id            = aws_security_group.db.id
  referenced_security_group_id = aws_security_group.db.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}
resource "aws_vpc_security_group_egress_rule" "lb_app" {
  security_group_id            = aws_security_group.lb.id
  referenced_security_group_id = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
}
resource "aws_vpc_security_group_egress_rule" "private" {
  for_each          = { app = aws_security_group.app.id, db = aws_security_group.db.id }
  security_group_id = each.value
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
  description       = "Private east-west traffic and outbound updates via NAT; no public ingress"
}
resource "aws_network_acl" "db" {
  vpc_id     = aws_vpc.this.id
  subnet_ids = [aws_subnet.tier["db_a"].id, aws_subnet.tier["db_b"].id]
  tags       = { Name = "${var.prefix}-db-nacl" }
}
resource "aws_network_acl_rule" "postgres" {
  for_each       = { for k, v in local.tiers : k => v if !v.public }
  network_acl_id = aws_network_acl.db.id
  rule_number    = 100 + index(sort([for k, v in local.tiers : k if !v.public]), each.key)
  egress         = false
  protocol       = "tcp"
  rule_action    = "allow"
  cidr_block     = each.value.cidr
  from_port      = 5432
  to_port        = 5432
}
resource "aws_network_acl_rule" "return" {
  network_acl_id = aws_network_acl.db.id
  rule_number    = 200
  egress         = false
  protocol       = "tcp"
  rule_action    = "allow"
  cidr_block     = "0.0.0.0/0"
  from_port      = 1024
  to_port        = 65535
}
resource "aws_network_acl_rule" "out_web" {
  for_each       = { http = 80, https = 443 }
  network_acl_id = aws_network_acl.db.id
  rule_number    = each.value
  egress         = true
  protocol       = "tcp"
  rule_action    = "allow"
  cidr_block     = "0.0.0.0/0"
  from_port      = each.value
  to_port        = each.value
}
resource "aws_network_acl_rule" "out_replication" {
  network_acl_id = aws_network_acl.db.id
  rule_number    = 110
  egress         = true
  protocol       = "tcp"
  rule_action    = "allow"
  cidr_block     = var.cidr
  from_port      = 5432
  to_port        = 5432
}
resource "aws_network_acl_rule" "out_return" {
  network_acl_id = aws_network_acl.db.id
  rule_number    = 200
  egress         = true
  protocol       = "tcp"
  rule_action    = "allow"
  cidr_block     = var.cidr
  from_port      = 1024
  to_port        = 65535
}
output "config" {
  value = {
    vpc_id       = aws_vpc.this.id
    subnets      = { for k, v in aws_subnet.tier : k => v.id }
    cidrs        = { for k, v in local.tiers : k => v.cidr }
    zones        = var.zones
    lb_sg        = aws_security_group.lb.id
    app_sg       = aws_security_group.app.id
    db_sg        = aws_security_group.db.id
    server_ip    = cidrhost(local.tiers.app_a.cidr, 10)
    primary_ip   = cidrhost(local.tiers.db_a.cidr, 10)
    replica_ip   = cidrhost(local.tiers.db_b.cidr, 10)
    egress_ready = aws_route_table.private.id
  }
  depends_on = [aws_route_table_association.tier]
}
