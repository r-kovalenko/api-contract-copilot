mock_provider "aws" {
  override_during = plan
}
variables {
  alb_arn          = "arn:aws:elasticloadbalancing:us-east-1:123456789012:loadbalancer/app/demo/0123456789abcdef"
  certificate_arn  = "arn:aws:acm:us-east-1:123456789012:certificate/11111111-1111-1111-1111-111111111111"
  target_group_arn = "arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/demo/0123456789abcdef"
  pool_arn         = "arn:aws:cognito-idp:us-east-1:123456789012:userpool/us-east-1_example"
  client_id        = "democlient"
  pool_domain      = "demo"
}
run "https_only" {
  command = plan
  assert {
    condition     = aws_lb_listener.app.protocol == "HTTPS" && aws_lb_listener.app.port == 443 && aws_lb_listener.app.ssl_policy == "ELBSecurityPolicy-TLS13-1-2-2021-06"
    error_message = "Require the reviewed HTTPS policy."
  }
}
run "authenticate_before_forward" {
  command = plan
  assert {
    condition     = length(aws_lb_listener.app.default_action) == 2 && aws_lb_listener.app.default_action[0].type == "authenticate-cognito" && aws_lb_listener.app.default_action[0].authenticate_cognito[0].on_unauthenticated_request == "authenticate" && aws_lb_listener.app.default_action[0].authenticate_cognito[0].session_timeout == 3600 && aws_lb_listener.app.default_action[1].target_group_arn == var.target_group_arn
    error_message = "Require Cognito before forwarding."
  }
}
