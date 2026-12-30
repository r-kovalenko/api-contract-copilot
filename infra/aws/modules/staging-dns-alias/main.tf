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
    error_message = "Use the exact lower-case staging hostname."
  }
}
variable "public_zone_id" { type = string }
variable "alb_zone_id" { type = string }
variable "alb_dns_name" {
  type = string
  validation {
    condition     = can(regex("^[a-zA-Z0-9-]+\\.[a-z0-9-]+\\.elb\\.amazonaws\\.com$", var.alb_dns_name))
    error_message = "Supply the AWS commercial region ALB dns_name output."
  }
}
resource "aws_route53_record" "app" {
  zone_id         = var.public_zone_id
  name            = var.hostname
  type            = "A"
  allow_overwrite = false
  alias {
    name                   = var.alb_dns_name
    zone_id                = var.alb_zone_id
    evaluate_target_health = true
  }
}
output "fqdn" { value = aws_route53_record.app.fqdn }
