variable "prefix" { type = string }
variable "min_length" { type = number }
resource "random_password" "credential" {
  for_each         = toset(["admin", "app_rw", "app_ro", "replication", "secret_key", "k3s_token", "grafana"])
  length           = max(var.min_length, 40)
  special          = true
  override_special = "!@#%+-_"
  min_lower        = 2
  min_upper        = 2
  min_numeric      = 2
  min_special      = 2
}
resource "aws_ssm_parameter" "credential" {
  for_each = random_password.credential
  name     = "/${var.prefix}/${each.key}"
  type     = "SecureString"
  value    = each.value.result
  tags     = { Name = "${var.prefix}-${each.key}" }
}
