terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "service_arn" {
  type = string
  validation {
    condition     = can(regex("^arn:aws:ecs:[a-z0-9-]+:[0-9]{12}:service/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+$", var.service_arn))
    error_message = "Supply a single long-format ECS service ARN."
  }
}
variable "topic_arn" {
  type = string
  validation {
    condition     = can(regex("^arn:aws:sns:[a-z0-9-]+:[0-9]{12}:[A-Za-z0-9_-]+$", var.topic_arn))
    error_message = "Supply an existing standard SNS topic ARN."
  }
}
resource "aws_cloudwatch_event_rule" "failure" {
  name = "copilot-staging-deployment-failed"
  event_pattern = jsonencode({
    source        = ["aws.ecs"]
    "detail-type" = ["ECS Deployment State Change"]
    resources     = [var.service_arn]
    detail        = { eventName = ["SERVICE_DEPLOYMENT_FAILED"] }
  })
}
resource "aws_cloudwatch_event_target" "operator" {
  rule      = aws_cloudwatch_event_rule.failure.name
  target_id = "NotifyStagingOperator"
  arn       = var.topic_arn
  input     = jsonencode({ message = "Copilot staging deployment failed. Verify the rollback revision and target health before retrying." })
}
output "rule_arn" { value = aws_cloudwatch_event_rule.failure.arn }
