mock_provider "aws" {
  override_during = plan
}

run "separate_groups" {
  command = plan
  assert {
    condition     = length(aws_cloudwatch_log_group.app) == 2 && output.log_groups["frontend"] != output.log_groups["backend"] && alltrue([for group in aws_cloudwatch_log_group.app : group.retention_in_days == 7])
    error_message = "Use distinct groups and expire logs."
  }
}
run "no_infinite_retention" {
  command = plan
  variables { retention_days = 0 }
  expect_failures = [var.retention_days]
}
