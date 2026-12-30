mock_provider "aws" {
  override_during = plan
}
variables {
  db_instance_identifier = "api-contract-copilot-staging"
  notification_topic_arn = "arn:aws:sns:us-east-1:123456789012:demo"
}
run "pressure_thresholds" {
  command = plan
  assert {
    condition     = aws_cloudwatch_metric_alarm.db["storage"].threshold == 4294967296 && aws_cloudwatch_metric_alarm.db["storage"].comparison_operator == "LessThanOrEqualToThreshold" && aws_cloudwatch_metric_alarm.db["cpu"].threshold == 85 && aws_cloudwatch_metric_alarm.db["cpu"].comparison_operator == "GreaterThanOrEqualToThreshold"
    error_message = "Check low storage and high CPU independently."
  }
}
run "alarm_and_recovery" {
  command = plan
  assert {
    condition     = alltrue([for alarm in aws_cloudwatch_metric_alarm.db : alarm.dimensions["DBInstanceIdentifier"] == var.db_instance_identifier && one(alarm.alarm_actions) == var.notification_topic_arn && one(alarm.ok_actions) == var.notification_topic_arn])
    error_message = "Require alarm and recovery notifications for the selected database."
  }
}
run "reject_empty_topic" {
  command = plan
  variables { notification_topic_arn = "" }
  expect_failures = [var.notification_topic_arn]
}