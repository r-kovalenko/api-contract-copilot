terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "db_instance_identifier" {
  type = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{0,62}$", var.db_instance_identifier))
    error_message = "Provide the staging database identifier."
  }
}
variable "notification_topic_arn" {
  type = string
  validation {
    condition     = can(regex("^arn:aws:sns:[a-z0-9-]+:[0-9]{12}:[A-Za-z0-9_-]+$", var.notification_topic_arn))
    error_message = "Provide a standard SNS topic ARN."
  }
}
locals {
  alarms = {
    cpu     = { metric = "CPUUtilization", operator = "GreaterThanOrEqualToThreshold", threshold = 85, statistic = "Average" }
    storage = { metric = "FreeStorageSpace", operator = "LessThanOrEqualToThreshold", threshold = 4294967296, statistic = "Minimum" }
  }
}
resource "aws_cloudwatch_metric_alarm" "db" {
  for_each            = local.alarms
  alarm_name          = "${var.db_instance_identifier}-staging-${each.key}"
  namespace           = "AWS/RDS"
  dimensions          = { DBInstanceIdentifier = var.db_instance_identifier }
  metric_name         = each.value.metric
  threshold           = each.value.threshold
  comparison_operator = each.value.operator
  statistic           = each.value.statistic
  period              = 300
  evaluation_periods  = 2
  treat_missing_data  = "missing"
  alarm_actions       = [var.notification_topic_arn]
  ok_actions          = [var.notification_topic_arn]
}
