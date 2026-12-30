mock_provider "aws" {
  override_during = plan
}
variables {
  hostname       = "stage.example.com"
  public_zone_id = "Z123456789"
  alb_zone_id    = "Z987654321"
  alb_dns_name   = "demo-123.us-east-1.elb.amazonaws.com"
}
run "alias_target" {
  command = plan
  assert {
    condition     = aws_route53_record.app.zone_id == var.public_zone_id && one(aws_route53_record.app.alias).zone_id == var.alb_zone_id && one(aws_route53_record.app.alias).evaluate_target_health && !aws_route53_record.app.allow_overwrite
    error_message = "Use the ALB target zone and preserve existing records."
  }
}
run "reject_wildcard" {
  command = plan
  variables { hostname = "*.example.com" }
  expect_failures = [var.hostname]
}
run "reject_external_target" {
  command = plan
  variables { alb_dns_name = "demo.us-east-1.elb.amazonaws.com.example.com" }
  expect_failures = [var.alb_dns_name]
}