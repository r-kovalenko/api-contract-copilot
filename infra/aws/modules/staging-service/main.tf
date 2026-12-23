terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}

variable "cluster_arn" { type = string }
variable "task_definition_arn" {
  type = string
  validation {
    condition     = can(regex("^arn:aws:ecs:[a-z0-9-]+:[0-9]{12}:task-definition:[a-zA-Z0-9_-]+:[1-9][0-9]*$", var.task_definition_arn))
    error_message = "Supply a revision-pinned ECS task definition ARN."
  }
}
variable "subnets" { type = set(string) }
variable "task_security_group_id" { type = string }
variable "target_group_arn" { type = string }
variable "assign_public_ip" {
  type    = bool
  default = false
}

resource "aws_ecs_service" "app" {
  name                               = "api-contract-copilot-staging"
  cluster                            = var.cluster_arn
  task_definition                    = var.task_definition_arn
  desired_count                      = 1
  launch_type                        = "FARGATE"
  wait_for_steady_state              = true
  health_check_grace_period_seconds  = 90
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = var.subnets
    security_groups  = [var.task_security_group_id]
    assign_public_ip = var.assign_public_ip
  }
  load_balancer {
    target_group_arn = var.target_group_arn
    container_name   = "frontend"
    container_port   = 8080
  }
}

output "service_name" { value = aws_ecs_service.app.name }
