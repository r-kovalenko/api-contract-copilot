mock_provider "aws" {
  override_during = plan
}
variables {
  load_balancer_suffix   = "app/demo/0123456789abcdef"
  target_group_suffix    = "targetgroup/demo/0123456789abcdef"
  notification_topic_arn = "arn:aws:sns:us-east-1:123456789012:demo"
}
run "missing_data_policy" {
  command = plan
  assert {
    condition     = aws_cloudwatch_metric_alarm.app["healthy"].treat_missing_data == "breaching" && aws_cloudwatch_metric_alarm.app["errors"].treat_missing_data == "notBreaching"
    error_message = "Missing health metrics need attention while idle error metrics are normal."
  }
}
run "notify_on_failure_and_recovery" {
  command = plan
  assert {
    condition     = alltrue([for a in aws_cloudwatch_metric_alarm.app : contains(a.alarm_actions, var.notification_topic_arn) && contains(a.ok_actions, var.notification_topic_arn) && a.dimensions["TargetGroup"] == var.target_group_suffix])
    error_message = "Notify the operator for both state transitions."
  }
}
run "reject_unconfigured_topic" {
  command = plan
  variables { notification_topic_arn = "" }
  expect_failures = [var.notification_topic_arn]
}
