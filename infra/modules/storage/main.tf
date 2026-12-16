variable "prefix" { type = string }
variable "account_id" { type = string }
variable "retention_days" { type = number }
data "aws_region" "current" {}
locals {
  buckets = { for purpose in ["files", "backups"] : purpose => "${var.prefix}-${var.account_id}-${purpose}" }
  python  = fileexists("${path.root}/../.venv/Scripts/python.exe") ? abspath("${path.root}/../.venv/Scripts/python.exe") : "python3"
}
# Learner Lab denies GetBucketObjectLockConfiguration used by aws_s3_bucket refresh.
# The lifecycle helper uses allowed create/head/tag/delete-empty APIs; security settings remain native Terraform resources.
resource "terraform_data" "bucket" {
  for_each = local.buckets
  input = {
    name    = each.value, prefix = var.prefix, region = data.aws_region.current.region,
    python  = local.python, directory = abspath("${path.root}/.."),
    windows = fileexists("${path.root}/../.venv/Scripts/python.exe")
  }
  provisioner "local-exec" {
    working_dir = self.input.directory
    interpreter = self.input.windows ? ["PowerShell", "-NoProfile", "-NonInteractive", "-Command"] : ["/bin/sh", "-c"]
    command     = "${self.input.windows ? "& " : ""}'${self.input.python}' -m scripts.manage_bucket ensure ${self.input.name} ${self.input.prefix} ${self.input.region}"
  }
  provisioner "local-exec" {
    when        = destroy
    working_dir = self.input.directory
    interpreter = self.input.windows ? ["PowerShell", "-NoProfile", "-NonInteractive", "-Command"] : ["/bin/sh", "-c"]
    command     = "${self.input.windows ? "& " : ""}'${self.input.python}' -m scripts.manage_bucket delete-empty ${self.input.name} ${self.input.prefix} ${self.input.region}"
  }
}
resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = local.buckets
  bucket                  = each.value
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
  depends_on              = [terraform_data.bucket]
}
resource "aws_s3_bucket_versioning" "this" {
  for_each = local.buckets
  bucket   = each.value
  versioning_configuration { status = "Enabled" }
  depends_on = [terraform_data.bucket]
}
resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = local.buckets
  bucket   = each.value
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
  depends_on = [terraform_data.bucket]
}
resource "aws_s3_bucket_policy" "tls" {
  for_each = local.buckets
  bucket   = each.value
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Sid       = "DenyInsecureTransport", Effect = "Deny", Principal = "*", Action = "s3:*",
    Resource  = ["arn:aws:s3:::${each.value}", "arn:aws:s3:::${each.value}/*"],
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
  depends_on = [terraform_data.bucket]
}
resource "aws_s3_bucket_lifecycle_configuration" "this" {
  for_each = local.buckets
  bucket   = each.value
  rule {
    id     = "version-retention"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = var.retention_days }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  dynamic "rule" {
    for_each = each.key == "backups" ? [1] : []
    content {
      id     = "backup-retention"
      status = "Enabled"
      filter {}
      expiration { days = var.retention_days }
    }
  }
  dynamic "rule" {
    for_each = each.key == "files" ? [1] : []
    content {
      id     = "cold-attachments"
      status = "Enabled"
      filter { object_size_greater_than = 131072 }
      transition {
        days          = 30
        storage_class = "STANDARD_IA"
      }
    }
  }
  depends_on = [aws_s3_bucket_versioning.this]
}
resource "aws_ecr_repository" "app" {
  name                 = "${var.prefix}-app"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}
output "files_bucket" {
  value      = local.buckets.files
  depends_on = [terraform_data.bucket]
}
output "backup_bucket" {
  value      = local.buckets.backups
  depends_on = [terraform_data.bucket]
}
output "registry" { value = aws_ecr_repository.app.repository_url }
