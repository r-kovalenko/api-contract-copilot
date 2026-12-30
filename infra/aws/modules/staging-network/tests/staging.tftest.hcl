mock_provider "aws" {
  override_during = plan
}
variables {
  vpc_id                = "vpc-01234567"
  alb_security_group_id = "sg-01234567"
}
run "restricted_ports" {
  command = plan
  assert {
    condition     = aws_vpc_security_group_ingress_rule.proxy.referenced_security_group_id == var.alb_security_group_id && aws_vpc_security_group_ingress_rule.proxy.from_port == 8080 && aws_vpc_security_group_ingress_rule.proxy.to_port == 8080 && aws_vpc_security_group_ingress_rule.database.from_port == 5432 && aws_vpc_security_group_egress_rule.database.to_port == 5432 && aws_vpc_security_group_egress_rule.https.to_port == 443
    error_message = "Keep proxy and database traffic on the designated ports."
  }
}
run "no_cidr_as_source" {
  command = plan
  variables { alb_security_group_id = "0.0.0.0/0" }
  expect_failures = [var.alb_security_group_id]
}
