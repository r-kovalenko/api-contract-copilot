terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "aws_account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Provide a twelve-digit staging account ID."
  }
}
variable "aws_region" {
  type = string
  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+$", var.aws_region))
    error_message = "Choose a commercial AWS region."
  }
}
variable "database_secret_name" {
  type = string
  validation {
    condition     = can(regex("^[A-Za-z0-9/_+=.@-]+-[A-Za-z0-9]{6}$", var.database_secret_name))
    error_message = "Supply the exact name from the application secret ARN including its six-character suffix."
  }
}
locals {
  scope      = "${var.aws_region}:${var.aws_account_id}"
  components = ["backend", "frontend"]
}
resource "aws_iam_policy" "execution" {
  name_prefix = "copilot-staging-execution-"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Sid = "RegistryLogin", Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = ["*"] },
      { Sid = "PullImages", Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"], Resource = [for c in local.components : "arn:aws:ecr:${local.scope}:repository/api-contract-copilot-staging/${c}"] },
      { Sid = "ReadApplicationSecret", Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = ["arn:aws:secretsmanager:${local.scope}:secret:${var.database_secret_name}"] },
      { Sid = "WriteLogStreams", Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = [for c in local.components : "arn:aws:logs:${local.scope}:log-group:/ecs/api-contract-copilot-staging/${c}:log-stream:*"] }
    ]
  })
}
output "execution_policy_arn" { value = aws_iam_policy.execution.arn }
