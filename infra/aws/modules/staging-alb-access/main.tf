terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "vpc_id" { type = string }
variable "owner_ipv4_cidr" {
  type = string
  validation {
    condition     = can(cidrnetmask(var.owner_ipv4_cidr)) && endswith(var.owner_ipv4_cidr, "/32")
    error_message = "Supply exactly one owner IPv4 address with a /32 prefix."
  }
}
variable "task_security_group_id" { type = string }

resource "aws_security_group" "alb" {
  name_prefix = "copilot-staging-alb-"
  vpc_id      = var.vpc_id
}
resource "aws_vpc_security_group_ingress_rule" "owner" {
  security_group_id = aws_security_group.alb.id
  cidr_ipv4         = var.owner_ipv4_cidr
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
resource "aws_vpc_security_group_egress_rule" "task" {
  security_group_id            = aws_security_group.alb.id
  referenced_security_group_id = var.task_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
}
resource "aws_vpc_security_group_egress_rule" "identity" {
  security_group_id = aws_security_group.alb.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
output "alb_security_group_id" { value = aws_security_group.alb.id }
