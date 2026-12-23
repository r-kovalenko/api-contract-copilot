mock_provider "aws" {
  override_during = plan
}

variables {
  cluster_arn            = "arn:aws:ecs:us-east-1:123456789012:cluster/demo"
  task_definition_arn    = "arn:aws:ecs:us-east-1:123456789012:task-definition:demo:4"
  subnets                = ["subnet-01234567", "subnet-12345678"]
  task_security_group_id = "sg-01234567"
  target_group_arn       = "arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/demo/0123456789abcdef"
}
run "automatic_recovery" {
  command = plan
  assert {
    condition     = aws_ecs_service.app.deployment_circuit_breaker[0].enable && aws_ecs_service.app.deployment_circuit_breaker[0].rollback && aws_ecs_service.app.wait_for_steady_state && !aws_ecs_service.app.network_configuration[0].assign_public_ip && one(aws_ecs_service.app.load_balancer).container_port == 8080
    error_message = "Require rollback protection and proxy-only traffic."
  }
}
run "reject_floating_revision" {
  command = plan
  variables { task_definition_arn = "demo" }
  expect_failures = [var.task_definition_arn]
}
