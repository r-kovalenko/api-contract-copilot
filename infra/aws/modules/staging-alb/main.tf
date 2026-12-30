terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "vpc_id" { type = string }
variable "public_subnets" {
  type = set(string)
  validation {
    condition     = length(var.public_subnets) >= 2
    error_message = "Provide distinct public subnets in at least two availability zones."
  }
}
variable "owner_security_group_id" { type = string }
variable "certificate_arn" { type = string }
variable "pool_arn" { type = string }
variable "client_id" { type = string }
variable "pool_domain" { type = string }

resource "aws_lb" "app" {
  name                       = "api-contract-copilot-staging"
  load_balancer_type         = "application"
  internal                   = false
  security_groups            = [var.owner_security_group_id]
  subnets                    = var.public_subnets
  drop_invalid_header_fields = true
  idle_timeout               = 120
}

module "target" {
  source = "../staging-target"
  vpc_id = var.vpc_id
}
module "listener" {
  source           = "../staging-listener"
  alb_arn          = aws_lb.app.arn
  certificate_arn  = var.certificate_arn
  target_group_arn = module.target.target_group_arn
  pool_arn         = var.pool_arn
  client_id        = var.client_id
  pool_domain      = var.pool_domain
}
output "target_group_arn" {
  value      = module.target.target_group_arn
  depends_on = [module.listener]
}
output "dns_name" { value = aws_lb.app.dns_name }
output "zone_id" { value = aws_lb.app.zone_id }
output "arn_suffix" { value = aws_lb.app.arn_suffix }
