mock_provider "aws" {
  override_during = plan
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
    }
  }
}

variables {
  aws_account_id     = "123456789012"
  aws_region         = "us-east-1"
  monthly_budget_usd = 10
  budget_email       = "synthetic@example.com"
}

run "restricted_identity_and_images" {
  command = plan
  assert {
    condition = (
      aws_iam_role.scan_review.name != aws_iam_role.github_publish.name &&
      aws_iam_role.scan_review.max_session_duration == 3600 &&
      aws_iam_role.scan_review.assume_role_policy == aws_iam_role.github_publish.assume_role_policy &&
      length(jsondecode(aws_iam_role_policy.scan_review.policy).Statement) == 1 &&
      jsondecode(aws_iam_role_policy.scan_review.policy).Statement[0].Effect == "Allow" &&
      jsondecode(aws_iam_role_policy.scan_review.policy).Statement[0].Action == ["ecr:DescribeImageScanFindings"] &&
      toset(jsondecode(aws_iam_role_policy.scan_review.policy).Statement[0].Resource) == toset([
        "arn:aws:ecr:us-east-1:123456789012:repository/api-contract-copilot-staging/backend",
        "arn:aws:ecr:us-east-1:123456789012:repository/api-contract-copilot-staging/frontend"
      ])
    )
    error_message = "Review sessions must only read findings for the two staging repositories."
  }
  assert {
    condition = (
      jsondecode(aws_iam_role.github_publish.assume_role_policy).Statement[0].Condition.StringEquals == {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:r-kovalenko/api-contract-copilot:environment:staging"
      } &&
      jsondecode(aws_iam_role.github_publish.assume_role_policy).Statement[0].Principal.Federated ==
      "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" &&
      length(jsondecode(aws_iam_role.github_publish.assume_role_policy).Statement) == 1
    )
    error_message = "OIDC must allow exactly the expected repository/environment and STS audience."
  }
  assert {
    condition = (
      length(jsondecode(aws_iam_role_policy.publish.policy).Statement) == 2 &&
      toset(jsondecode(aws_iam_role_policy.publish.policy).Statement[1].Resource) == toset([
        "arn:aws:ecr:us-east-1:123456789012:repository/api-contract-copilot-staging/backend",
        "arn:aws:ecr:us-east-1:123456789012:repository/api-contract-copilot-staging/frontend"
      ]) &&
      toset(jsondecode(aws_iam_role_policy.publish.policy).Statement[1].Action) == toset([
        "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage",
        "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage"
      ]) &&
      jsondecode(aws_iam_role_policy.publish.policy).Statement[0].Action == ["ecr:GetAuthorizationToken"] &&
      jsondecode(aws_iam_role_policy.publish.policy).Statement[0].Resource == "*"
    )
    error_message = "Publish role must not gain IAM, deployment, secret, deletion or other-repository access."
  }
  assert {
    condition = length(aws_ecr_repository.app) == 2 && alltrue([
      for repository in aws_ecr_repository.app :
      repository.image_tag_mutability == "IMMUTABLE" && !repository.force_delete &&
      repository.image_scanning_configuration[0].scan_on_push &&
      repository.encryption_configuration[0].encryption_type == "AES256"
    ])
    error_message = "Images must be encrypted, scanned and immutable; nonempty deletion must fail."
  }
  assert {
    condition = alltrue([for policy in aws_ecr_lifecycle_policy.app :
      length(jsondecode(policy.policy).rules) == 1 &&
      jsondecode(policy.policy).rules[0].selection.tagStatus == "untagged" &&
      jsondecode(policy.policy).rules[0].selection.countNumber == 7
    ])
    error_message = "Lifecycle must preserve tagged releases for rollback."
  }
  assert {
    condition = (
      length(aws_budgets_budget.learning.notification) == 4 &&
      length(aws_budgets_budget.learning.cost_filter) == 0 &&
      aws_budgets_budget.learning.limit_amount == "10" &&
      alltrue([for n in aws_budgets_budget.learning.notification :
        toset(n.subscriber_email_addresses) == toset(["synthetic@example.com"])
      ]) &&
      toset([for n in aws_budgets_budget.learning.notification : n.threshold if n.notification_type == "ACTUAL"]) == toset([50, 80, 100]) &&
      length([for n in aws_budgets_budget.learning.notification : n if n.notification_type == "FORECASTED" && n.threshold == 100]) == 1
    )
    error_message = "Budget must cover the account and send actual/forecast alerts to the chosen recipient."
  }
}

run "reuse_shared_oidc" {
  command = plan
  variables {
    existing_github_oidc_provider_arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
  }
  assert {
    condition     = length(aws_iam_openid_connect_provider.github) == 0
    error_message = "A shared OIDC provider must remain outside this stack's lifecycle."
  }
}

run "reject_other_account_provider" {
  command = plan
  variables {
    existing_github_oidc_provider_arn = "arn:aws:iam::999999999999:oidc-provider/token.actions.githubusercontent.com"
  }
  expect_failures = [var.existing_github_oidc_provider_arn]
}

run "reject_invalid_account" {
  command = plan
  variables { aws_account_id = "not-an-account" }
  expect_failures = [var.aws_account_id]
}

run "reject_zero_budget" {
  command = plan
  variables { monthly_budget_usd = 0 }
  expect_failures = [var.monthly_budget_usd]
}

run "reject_invalid_email" {
  command = plan
  variables { budget_email = "not-an-email" }
  expect_failures = [var.budget_email]
}
