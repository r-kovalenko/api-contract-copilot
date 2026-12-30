mock_provider "aws" {
  override_during = plan
}
variables {
  vpc_id                 = "vpc-01234567"
  owner_ipv4_cidr        = "192.0.2.10/32"
  task_security_group_id = "sg-01234567"
}
run "owner_https" {
  command = plan
  assert {
    condition     = aws_vpc_security_group_ingress_rule.owner.cidr_ipv4 == var.owner_ipv4_cidr && aws_vpc_security_group_ingress_rule.owner.from_port == 443 && aws_vpc_security_group_ingress_rule.owner.to_port == 443 && aws_vpc_security_group_egress_rule.task.referenced_security_group_id == var.task_security_group_id && aws_vpc_security_group_egress_rule.task.from_port == 8080 && aws_vpc_security_group_egress_rule.task.to_port == 8080
    error_message = "Restrict inbound HTTPS to the owner and proxy traffic to the task group."
  }
}
run "reject_public" {
  command = plan
  variables { owner_ipv4_cidr = "0.0.0.0/0" }
  expect_failures = [var.owner_ipv4_cidr]
}
run "reject_subnet" {
  command = plan
  variables { owner_ipv4_cidr = "192.0.2.0/24" }
  expect_failures = [var.owner_ipv4_cidr]
}
run "reject_invalid" {
  command = plan
  variables { owner_ipv4_cidr = "999.1.2.3/32" }
  expect_failures = [var.owner_ipv4_cidr]
}