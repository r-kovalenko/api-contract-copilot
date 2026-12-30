mock_provider "aws" {
  override_during = plan
}
variables {
  account_id = "123456789012"
  region     = "us-east-1"
}
override_resource {
  target          = aws_sns_topic.alerts
  override_during = plan
  values          = { arn = "arn:aws:sns:us-east-1:123456789012:api-contract-copilot-staging-alarms" }
}
run "restrict_publish" {
  command = plan
  assert {
    condition     = one(jsondecode(aws_sns_topic_policy.alarms.policy).Statement).Principal.Service == "cloudwatch.amazonaws.com" && one(jsondecode(aws_sns_topic_policy.alarms.policy).Statement).Action == "sns:Publish" && one(jsondecode(aws_sns_topic_policy.alarms.policy).Statement).Resource == output.notification_topic_arn
    error_message = "Grant CloudWatch publish only on the staging topic."
  }
}
run "scope_sources" {
  command = plan
  assert {
    condition     = one(jsondecode(aws_sns_topic_policy.alarms.policy).Statement).Condition.StringEquals["aws:SourceAccount"] == var.account_id && one(jsondecode(aws_sns_topic_policy.alarms.policy).Statement).Condition.ArnLike["aws:SourceArn"] == "arn:aws:cloudwatch:us-east-1:123456789012:alarm:api-contract-copilot-staging-*"
    error_message = "Restrict the source account, region and alarm prefix."
  }
}
run "reject_wildcards" {
  command = plan
  variables { account_id = "*" }
  expect_failures = [var.account_id]
}