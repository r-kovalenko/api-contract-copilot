# Staging DNS cutover

Use the approved public zone and the exact hostname covered by ACM and configured in Cognito. Pass the staging ALB dns_name and zone_id outputs as alb_dns_name and alb_zone_id. Apply only after authentication and owner ingress restrictions have been tested. This module manages one IPv4 alias. It does not replace an existing record on creation or provide DNS failover.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
