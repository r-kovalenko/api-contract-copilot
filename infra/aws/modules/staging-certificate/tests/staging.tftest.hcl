mock_provider "aws" {
  override_during = plan
}
variables {
  hostname       = "stage.example.com"
  public_zone_id = "Z0123456789"
}
run "single_dns_identity" {
  command = plan
  assert {
    condition     = aws_acm_certificate.app.validation_method == "DNS" && aws_acm_certificate.app.domain_name == var.hostname && aws_route53_record.validation.zone_id == var.public_zone_id && output.public_origin == "https://stage.example.com"
    error_message = "Require a DNS-validated certificate matching the public origin."
  }
}
run "no_wildcard" {
  command = plan
  variables { hostname = "*.example.com" }
  expect_failures = [var.hostname]
}
run "no_url" {
  command = plan
  variables { hostname = "https://stage.example.com" }
  expect_failures = [var.hostname]
}