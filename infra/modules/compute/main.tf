variable "prefix" { type = string }
variable "region" { type = string }
variable "network" { type = any }
variable "ami" { type = string }
variable "instance_profile" { type = string }
variable "node_instance_type" { type = string }
variable "server_instance_type" { type = string }
variable "db_instance_type" { type = string }
variable "files_bucket" { type = string }
variable "backup_bucket" { type = string }
variable "project" { type = any }
variable "app_owner" { type = string }

locals {
  fleet = {
    server  = { subnet = "app_a", ip = var.network.server_ip, role = "server", zone = var.network.zones[0] }
    agent_a = { subnet = "app_a", ip = cidrhost(var.network.cidrs.app_a, 11), role = "agent", zone = var.network.zones[0] }
    agent_b = { subnet = "app_b", ip = cidrhost(var.network.cidrs.app_b, 10), role = "agent", zone = var.network.zones[1] }
    primary = { subnet = "db_a", ip = var.network.primary_ip, role = "primary", zone = var.network.zones[0] }
    replica = { subnet = "db_b", ip = var.network.replica_ip, role = "replica", zone = var.network.zones[1] }
  }
}
resource "aws_launch_template" "role" {
  for_each      = local.fleet
  name_prefix   = "${var.prefix}-${each.key}-"
  image_id      = var.ami
  instance_type = contains(["primary", "replica"], each.key) ? var.db_instance_type : (each.key == "server" ? var.server_instance_type : var.node_instance_type)
  iam_instance_profile { name = var.instance_profile }
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
    instance_metadata_tags      = "enabled"
  }
  network_interfaces {
    device_index                = 0
    associate_public_ip_address = false
    subnet_id                   = var.network.subnets[each.value.subnet]
    private_ip_address          = each.value.ip
    security_groups             = [contains(["primary", "replica"], each.key) ? var.network.db_sg : var.network.app_sg]
    delete_on_termination       = true
  }
  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_size           = 12
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }
  dynamic "block_device_mappings" {
    for_each = contains(["primary", "replica"], each.key) ? [1] : []
    content {
      device_name = "/dev/sdf"
      ebs {
        volume_size           = 16
        volume_type           = "gp3"
        encrypted             = true
        delete_on_termination = true
      }
    }
  }
  user_data = base64gzip(templatefile("${path.module}/../../cloud-init.yaml.tftpl", {
    bootstrap = base64encode(file("${path.module}/../../bootstrap.py"))
    backup    = base64encode(file("${path.module}/../../backup.py"))
    config = base64encode(jsonencode({
      prefix       = var.prefix, region = var.region, role = each.value.role, zone = each.value.zone, node_ip = each.value.ip,
      server_ip    = var.network.server_ip, primary_ip = var.network.primary_ip, replica_ip = var.network.replica_ip,
      app_cidrs    = [var.network.cidrs.app_a, var.network.cidrs.app_b],
      db_cidrs     = [var.network.cidrs.db_a, var.network.cidrs.db_b],
      files_bucket = var.files_bucket, backup_bucket = var.backup_bucket,
      project      = var.project, owner = var.app_owner,
    }))
  }))
  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${var.prefix}-${each.key}", Project = var.prefix, Role = each.value.role }
  }
  tag_specifications {
    resource_type = "volume"
    tags          = { Project = var.prefix, Role = each.value.role }
  }
}
resource "aws_instance" "role" {
  for_each      = local.fleet
  instance_type = contains(["primary", "replica"], each.key) ? var.db_instance_type : (each.key == "server" ? var.server_instance_type : var.node_instance_type)
  lifecycle {
    # Template revisions are for replacement VMs; editing startup code must not destroy existing database disks.
    ignore_changes = [launch_template[0].version, user_data]
  }
  launch_template {
    id      = aws_launch_template.role[each.key].id
    version = aws_launch_template.role[each.key].latest_version
  }
  tags = { Name = "${var.prefix}-${each.key}", Project = var.prefix, Role = each.value.role }
}
resource "aws_lb" "app" {
  name                       = "${var.prefix}-alb"
  internal                   = false
  load_balancer_type         = "application"
  security_groups            = [var.network.lb_sg]
  subnets                    = [var.network.subnets.public_a, var.network.subnets.public_b]
  drop_invalid_header_fields = true
}
resource "aws_lb_target_group" "app" {
  name     = "${var.prefix}-app"
  port     = 80
  protocol = "HTTP"
  vpc_id   = var.network.vpc_id
  health_check {
    path                = "/readyz"
    matcher             = "200"
    interval            = 15
    healthy_threshold   = 2
    unhealthy_threshold = 2
  }
  deregistration_delay = 15
}
resource "aws_lb_target_group_attachment" "node" {
  for_each         = { for k, v in local.fleet : k => v if contains(["server", "agent"], v.role) }
  target_group_arn = aws_lb_target_group.app.arn
  target_id        = aws_instance.role[each.key].id
  port             = 80
}
resource "tls_private_key" "lab" { algorithm = "RSA" }
resource "tls_self_signed_cert" "lab" {
  private_key_pem       = tls_private_key.lab.private_key_pem
  validity_period_hours = 720
  allowed_uses          = ["key_encipherment", "digital_signature", "server_auth"]
  dns_names             = [aws_lb.app.dns_name]
  subject { common_name = aws_lb.app.dns_name }
}
resource "aws_acm_certificate" "lab" {
  private_key      = tls_private_key.lab.private_key_pem
  certificate_body = tls_self_signed_cert.lab.cert_pem
}
resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.app.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = aws_acm_certificate.lab.arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.app.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type = "redirect"
    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}
output "instance_ids" { value = { for k, v in aws_instance.role : k => v.id } }
output "server_id" { value = aws_instance.role["server"].id }
output "primary_id" { value = aws_instance.role["primary"].id }
output "replica_id" { value = aws_instance.role["replica"].id }
output "lb_dns" { value = aws_lb.app.dns_name }
output "lb_suffix" { value = aws_lb.app.arn_suffix }
output "target_suffix" { value = aws_lb_target_group.app.arn_suffix }
