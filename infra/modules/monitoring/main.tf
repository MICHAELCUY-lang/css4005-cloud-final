variable "prefix" { type = string }
variable "region" { type = string }
variable "instance_ids" { type = map(string) }
variable "lb_suffix" { type = string }
variable "target_suffix" { type = string }
variable "cpu_threshold" { type = number }
variable "errors_threshold" { type = number }
variable "notification_email" { type = string }
resource "aws_cloudwatch_log_group" "app" {
  name              = "/${var.prefix}/app"
  retention_in_days = 7
}
resource "aws_cloudwatch_log_group" "db" {
  name              = "/${var.prefix}/db"
  retention_in_days = 7
}
resource "aws_sns_topic" "alerts" { name = "${var.prefix}-alerts" }
resource "aws_sns_topic_subscription" "email" {
  count     = var.notification_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.notification_email
}
resource "aws_cloudwatch_metric_alarm" "cpu" {
  for_each            = var.instance_ids
  alarm_name          = "${var.prefix}-${each.key}-cpu"
  namespace           = "AWS/EC2"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 2
  threshold           = var.cpu_threshold
  comparison_operator = "GreaterThanThreshold"
  dimensions          = { InstanceId = each.value }
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
locals {
  lb_alarms = {
    errors    = { metric = "HTTPCode_Target_5XX_Count", statistic = "Sum", threshold = var.errors_threshold }
    latency   = { metric = "TargetResponseTime", statistic = "Average", threshold = 1 }
    unhealthy = { metric = "UnHealthyHostCount", statistic = "Maximum", threshold = 0 }
  }
}
resource "aws_cloudwatch_metric_alarm" "lb" {
  for_each            = local.lb_alarms
  alarm_name          = "${var.prefix}-${each.key}"
  namespace           = "AWS/ApplicationELB"
  metric_name         = each.value.metric
  statistic           = each.key == "latency" ? null : each.value.statistic
  extended_statistic  = each.key == "latency" ? "p95" : null
  period              = 60
  evaluation_periods  = 2
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  dimensions          = { LoadBalancer = var.lb_suffix, TargetGroup = var.target_suffix }
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
resource "aws_cloudwatch_query_definition" "request" {
  name            = "${var.prefix}/trace-request"
  log_group_names = [aws_cloudwatch_log_group.app.name]
  query_string    = "fields @timestamp, @message | parse @message /\"request_id\":\\s*\"(?<request_id>[^\"]+)\"/ | filter request_id = 'REPLACE_REQUEST_ID' | sort @timestamp asc"
}
resource "aws_cloudwatch_dashboard" "platform" {
  dashboard_name = "${var.prefix}-platform"
  dashboard_body = jsonencode({ widgets = [
    { type = "metric", width = 12, height = 6, properties = {
      title = "ALB requests, errors and latency", region = var.region, period = 60,
      metrics = [
        ["AWS/ApplicationELB", "RequestCount", "LoadBalancer", var.lb_suffix, { stat = "Sum" }],
        ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", var.lb_suffix, { stat = "Sum" }],
        ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", var.lb_suffix, { stat = "p95", yAxis = "right" }]
      ]
    } },
    { type = "metric", width = 12, height = 6, properties = {
      title   = "VM CPU", region = var.region, period = 300,
      metrics = [for k, v in var.instance_ids : ["AWS/EC2", "CPUUtilization", "InstanceId", v, { label = k }]]
    } },
    { type = "metric", width = 12, height = 6, properties = {
      title = "Database replication lag and connections", region = var.region, period = 60,
      metrics = [
        ["${var.prefix}/Database", "ReplicationLag", "Role", "replica", { stat = "Maximum" }],
        ["${var.prefix}/Database", "Connections", "Role", "primary", { stat = "Average", yAxis = "right" }]
      ]
    } },
    { type = "metric", width = 12, height = 6, properties = {
      title   = "Host memory utilization", region = var.region, period = 60,
      metrics = [for k, v in var.instance_ids : ["${var.prefix}/Host", "mem_used_percent", "InstanceId", v, { label = k }]]
    } }
  ] })
}
