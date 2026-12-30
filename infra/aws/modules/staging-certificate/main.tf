terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "hostname" {
  type = string
  validation {
    condition     = length(var.hostname) <= 253 && can(regex("^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$", var.hostname))
    error_message = "Use one lowercase DNS hostname without wildcard, protocol or port."
  }
}
variable "public_zone_id" { type = string }

resource "aws_acm_certificate" "app" {
  domain_name       = var.hostname
  validation_method = "DNS"
  lifecycle { create_before_destroy = true }
}
locals {
  challenge = one(aws_acm_certificate.app.domain_validation_options)
}
resource "aws_route53_record" "validation" {
  zone_id = var.public_zone_id
  name    = local.challenge.resource_record_name
  type    = local.challenge.resource_record_type
  records = [local.challenge.resource_record_value]
  ttl     = 300
}
resource "aws_acm_certificate_validation" "app" {
  certificate_arn         = aws_acm_certificate.app.arn
  validation_record_fqdns = [aws_route53_record.validation.fqdn]
}
output "certificate_arn" { value = aws_acm_certificate_validation.app.certificate_arn }
output "public_origin" { value = "https://${var.hostname}" }
