mock_provider "aws" {
  override_during = plan
}
run "default_cluster" {
  command = plan
  assert {
    condition     = output.cluster_name == "api-contract-copilot-staging" && one(aws_ecs_cluster.app.setting).value == "disabled"
    error_message = "Keep staging isolated with optional telemetry disabled by default."
  }
}
run "explicit_insights" {
  command = plan
  variables { enable_container_insights = true }
  assert {
    condition     = one(aws_ecs_cluster.app.setting).name == "containerInsights" && one(aws_ecs_cluster.app.setting).value == "enabled"
    error_message = "Honor the explicit monitoring choice."
  }
}