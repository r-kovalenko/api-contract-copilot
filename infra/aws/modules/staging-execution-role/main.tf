terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "aws_account_id" { type = string }
variable "aws_region" { type = string }
variable "database_secret_name" { type = string }

module "permissions" {
  source               = "../staging-execution-policy"
  aws_region           = var.aws_region
  aws_account_id       = var.aws_account_id
  database_secret_name = var.database_secret_name
}

resource "aws_iam_role" "execution" {
  name_prefix = "copilot-staging-execution-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = var.aws_account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:ecs:${var.aws_region}:${var.aws_account_id}:*" }
      }
    }]
  })
}
resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = module.permissions.execution_policy_arn
}
output "execution_role_arn" {
  value      = aws_iam_role.execution.arn
  depends_on = [aws_iam_role_policy_attachment.execution]
}
