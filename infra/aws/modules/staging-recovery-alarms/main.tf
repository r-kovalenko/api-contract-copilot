terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "load_balancer_suffix" { type = string }
variable "target_group_suffix" { type = string }
variable "notification_topic_arn" {
  type = string
  validation {
    condition     = can(regex("^arn:aws:sns:[a-z0-9-]+:[0-9]{12}:[A-Za-z0-9_-]+$", var.notification_topic_arn))
    error_message = "Supply a standard SNS topic ARN."
  }
}
locals {
  checks = {
    healthy = { metric = "HealthyHostCount", stat = "Maximum", operator = "LessThanThreshold", threshold = 1, missing = "breaching" }
    errors  = { metric = "HTTPCode_Target_5XX_Count", stat = "Sum", operator = "GreaterThanOrEqualToThreshold", threshold = 1, missing = "notBreaching" }
  }
}
resource "aws_cloudwatch_metric_alarm" "app" {
  for_each            = local.checks
  alarm_name          = "api-contract-copilot-staging-${each.key}"
  namespace           = "AWS/ApplicationELB"
  metric_name         = each.value.metric
  statistic           = each.value.stat
  comparison_operator = each.value.operator
  threshold           = each.value.threshold
  treat_missing_data  = each.value.missing
  period              = 60
  evaluation_periods  = 2
  dimensions = {
    LoadBalancer = var.load_balancer_suffix
    TargetGroup  = var.target_group_suffix
  }
  alarm_actions = [var.notification_topic_arn]
  ok_actions    = [var.notification_topic_arn]
}
