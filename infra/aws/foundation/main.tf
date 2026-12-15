locals {
  prefix       = "api-contract-copilot-staging"
  repositories = toset(["backend", "frontend"])
  oidc_arn = var.existing_github_oidc_provider_arn != null ? var.existing_github_oidc_provider_arn : (
    aws_iam_openid_connect_provider.github[0].arn
  )
  repository_arns = [for name in sort(tolist(local.repositories)) :
    "arn:aws:ecr:${var.aws_region}:${var.aws_account_id}:repository/${local.prefix}/${name}"
  ]
}

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.existing_github_oidc_provider_arn == null ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  # AWS validates GitHub using its trusted CA library; no hardcoded TLS thumbprint.
}

resource "aws_ecr_repository" "app" {
  for_each             = local.repositories
  name                 = "${local.prefix}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  encryption_configuration {
    encryption_type = "AES256"
  }
  image_scanning_configuration {
    scan_on_push = true
  }
}

# Retain tagged releases for rollback. Only abandoned, untagged layers expire.
resource "aws_ecr_lifecycle_policy" "app" {
  for_each   = aws_ecr_repository.app
  repository = each.value.name
  policy = jsonencode({ rules = [{
    rulePriority = 1
    description  = "Expire untagged images after seven days"
    selection = {
      tagStatus   = "untagged"
      countType   = "sinceImagePushed"
      countUnit   = "days"
      countNumber = 7
    }
    action = { type = "expire" }
  }] })
}

locals {
  staging_trust = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = local.oidc_arn }
      Condition = { StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:r-kovalenko/api-contract-copilot:environment:staging"
      } }
    }]
  })
}

resource "aws_iam_role" "github_publish" {
  name                 = "${local.prefix}-github-publish"
  max_session_duration = 3600
  assume_role_policy   = local.staging_trust
}

resource "aws_iam_role" "scan_review" {
  name                 = "${local.prefix}-scan-review"
  max_session_duration = 3600
  assume_role_policy   = local.staging_trust
}

resource "aws_iam_role_policy" "scan_review" {
  name = "read-project-scan-findings"
  role = aws_iam_role.scan_review.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ecr:DescribeImageScanFindings"]
      Resource = local.repository_arns
    }]
  })
}

resource "aws_iam_role_policy" "publish" {
  name = "publish-only-project-images"
  role = aws_iam_role.github_publish.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "RegistryAuthentication"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken"]
        Resource = "*" # This action does not support repository-level resources.
      },
      {
        Sid    = "ProjectImagesOnly"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer",
          "ecr:BatchGetImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
          "ecr:CompleteLayerUpload", "ecr:PutImage"
        ]
        Resource = local.repository_arns
      }
    ]
  })
}

# Account-wide deliberately includes untagged networking and other surprise costs.
resource "aws_budgets_budget" "learning" {
  account_id   = var.aws_account_id
  name         = "${local.prefix}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  dynamic "notification" {
    for_each = toset([50, 80, 100])
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}
