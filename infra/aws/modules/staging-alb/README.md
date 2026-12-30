# Staging application load balancer

This module combines the staging target group and authenticated listener. Supply the owner-only HTTPS security group and public subnets verified to span two availability zones in the same VPC. The module checks distinct subnet IDs only. Provide the ACM certificate and dedicated Cognito settings before deployment.

Use dns_name and zone_id for the DNS alias. Pass target_group_arn to the ECS service after the listener is attached. No HTTP listener is created. The idle timeout is 120 seconds to accommodate streaming responses.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
