mock_provider "aws" {
  override_during = plan
}
variables {
  service_arn = "arn:aws:ecs:us-east-1:123456789012:service/demo/staging"
  topic_arn   = "arn:aws:sns:us-east-1:123456789012:demo"
}
run "match_failure_only" {
  command = plan
  assert {
    condition     = one(jsondecode(aws_cloudwatch_event_rule.failure.event_pattern).resources) == var.service_arn && one(jsondecode(aws_cloudwatch_event_rule.failure.event_pattern).detail.eventName) == "SERVICE_DEPLOYMENT_FAILED"
    error_message = "Scope failures to the selected service."
  }
}
run "fixed_notification" {
  command = plan
  assert {
    condition     = aws_cloudwatch_event_target.operator.arn == var.topic_arn && length(keys(jsondecode(aws_cloudwatch_event_target.operator.input))) == 1 && strcontains(jsondecode(aws_cloudwatch_event_target.operator.input).message, "rollback")
    error_message = "Send only the fixed recovery prompt."
  }
}
run "reject_wildcard" {
  command = plan
  variables { service_arn = "arn:aws:ecs:us-east-1:123456789012:service/demo/*" }
  expect_failures = [var.service_arn]
}