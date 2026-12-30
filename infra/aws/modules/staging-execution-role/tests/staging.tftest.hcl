mock_provider "aws" {
  override_during = plan
}
variables {
  aws_account_id       = "123456789012"
  aws_region           = "us-east-1"
  database_secret_name = "stage/app-abc123"
}
run "scoped_trust" {
  command = plan
  assert {
    condition     = jsondecode(aws_iam_role.execution.assume_role_policy).Statement[0].Principal.Service == "ecs-tasks.amazonaws.com" && jsondecode(aws_iam_role.execution.assume_role_policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "123456789012" && jsondecode(aws_iam_role.execution.assume_role_policy).Statement[0].Condition.ArnLike["aws:SourceArn"] == "arn:aws:ecs:us-east-1:123456789012:*"
    error_message = "Restrict execution trust to ECS tasks in the staging account and region."
  }
}
run "attach_scoped_policy" {
  command = plan
  override_module {
    target  = module.permissions
    outputs = { execution_policy_arn = "arn:aws:iam::123456789012:policy/demo" }
  }
  assert {
    condition     = aws_iam_role_policy_attachment.execution.policy_arn == "arn:aws:iam::123456789012:policy/demo"
    error_message = "Attach the reviewed execution policy."
  }
}