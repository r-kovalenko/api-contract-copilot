terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}

variable "retention_days" {
  type    = number
  default = 7
  validation {
    condition     = contains([1, 3, 5, 7, 14, 30], var.retention_days)
    error_message = "Choose 1, 3, 5, 7, 14 or 30 days for synthetic staging logs."
  }
}

resource "aws_cloudwatch_log_group" "app" {
  for_each          = toset(["frontend", "backend"])
  name              = "/ecs/api-contract-copilot-staging/${each.key}"
  retention_in_days = var.retention_days
  tags              = { Environment = "staging", Component = each.key }
}

output "log_groups" {
  value = { for name, group in aws_cloudwatch_log_group.app : name => group.name }
}
output "stream_arns" {
  value = { for name, group in aws_cloudwatch_log_group.app : name => "${group.arn}:log-stream:*" }
}
