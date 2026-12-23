mock_provider "aws" {
  override_during = plan
}
variables {
  aws_account_id       = "123456789012"
  aws_region           = "us-east-1"
  database_secret_name = "stage/app-abc123"
}
run "limited_execution" {
  command = plan
  assert {
    condition     = length(jsondecode(aws_iam_policy.execution.policy).Statement) == 4 && alltrue([for s in jsondecode(aws_iam_policy.execution.policy).Statement : !contains(s.Resource, "*") || (length(s.Action) == 1 && s.Action[0] == "ecr:GetAuthorizationToken")])
    error_message = "Only ECR login may have unrestricted resource scope."
  }
  assert {
    condition     = one([for s in jsondecode(aws_iam_policy.execution.policy).Statement : s.Resource[0] if s.Sid == "ReadApplicationSecret"]) == "arn:aws:secretsmanager:us-east-1:123456789012:secret:stage/app-abc123"
    error_message = "Restrict reads to one application secret."
  }
}
run "two_repositories" {
  command = plan
  assert {
    condition     = toset(one([for s in jsondecode(aws_iam_policy.execution.policy).Statement : s.Resource if s.Sid == "PullImages"])) == toset([for c in ["frontend", "backend"] : "arn:aws:ecr:us-east-1:123456789012:repository/api-contract-copilot-staging/${c}"])
    error_message = "Only pull the staging image pair."
  }
}
run "no_secret_wildcards" {
  command = plan
  variables { database_secret_name = "stage/*-abc123" }
  expect_failures = [var.database_secret_name]
}
