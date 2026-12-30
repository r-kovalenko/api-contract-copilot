mock_provider "aws" {
  override_during = plan
}
variables {
  vpc_id                  = "vpc-01234567"
  public_subnets          = ["subnet-01234567", "subnet-12345678"]
  owner_security_group_id = "sg-01234567"
  certificate_arn         = "arn:aws:acm:us-east-1:123456789012:certificate/11111111-1111-1111-1111-111111111111"
  pool_arn                = "arn:aws:cognito-idp:us-east-1:123456789012:userpool/us-east-1_example"
  client_id               = "democlient"
  pool_domain             = "demo"
}
run "owner_group_only" {
  command = plan
  assert {
    condition     = one(aws_lb.app.security_groups) == var.owner_security_group_id && aws_lb.app.drop_invalid_header_fields && aws_lb.app.idle_timeout == 120
    error_message = "Scope ingress to the owner group and allow long-lived streams."
  }
}
run "reject_single_subnet" {
  command = plan
  variables { public_subnets = ["subnet-01234567"] }
  expect_failures = [var.public_subnets]
}