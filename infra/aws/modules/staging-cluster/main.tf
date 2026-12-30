terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "enable_container_insights" {
  type    = bool
  default = false
}
resource "aws_ecs_cluster" "app" {
  name = "api-contract-copilot-staging"
  setting {
    name  = "containerInsights"
    value = var.enable_container_insights ? "enabled" : "disabled"
  }
  configuration {
    execute_command_configuration {
      logging = "DEFAULT"
    }
  }
  tags = { Environment = "staging", Project = "api-contract-copilot" }
}
output "cluster_arn" { value = aws_ecs_cluster.app.arn }
output "cluster_name" { value = aws_ecs_cluster.app.name }
