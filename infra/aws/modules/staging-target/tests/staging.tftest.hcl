mock_provider "aws" {
  override_during = plan
}

run "probe_proxy_readiness" {
  command = plan
  variables { vpc_id = "vpc-0123456789abcdef0" }
  assert {
    condition     = aws_lb_target_group.app.target_type == "ip" && aws_lb_target_group.app.port == 8080 && aws_lb_target_group.app.health_check[0].path == "/api/ready" && aws_lb_target_group.app.health_check[0].matcher == "200"
    error_message = "Route only to ready proxy targets."
  }
}

run "reject_invalid_vpc" {
  command = plan
  variables { vpc_id = "subnet-12345678" }
  expect_failures = [var.vpc_id]
}
