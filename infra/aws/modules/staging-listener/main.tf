terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "alb_arn" { type = string }
variable "certificate_arn" { type = string }
variable "target_group_arn" { type = string }
variable "pool_arn" { type = string }
variable "client_id" { type = string }
variable "pool_domain" { type = string }

resource "aws_lb_listener" "app" {
  load_balancer_arn = var.alb_arn
  port              = 443
  protocol          = "HTTPS"
  certificate_arn   = var.certificate_arn
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  default_action {
    type  = "authenticate-cognito"
    order = 1
    authenticate_cognito {
      user_pool_arn              = var.pool_arn
      user_pool_client_id        = var.client_id
      user_pool_domain           = var.pool_domain
      on_unauthenticated_request = "authenticate"
      session_timeout            = 3600
      scope                      = "openid"
    }
  }
  default_action {
    type             = "forward"
    order            = 2
    target_group_arn = var.target_group_arn
  }
}
output "listener_arn" { value = aws_lb_listener.app.arn }
