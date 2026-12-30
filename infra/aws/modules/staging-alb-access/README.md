# Owner access to the staging load balancer

Provide the owner's current public IPv4 /32 through private configuration. Update it when the address changes. Attach only this group to the ALB and keep Cognito authentication on the HTTPS listener. IP filtering alone cannot identify a person behind shared NAT.

Use alb_security_group_id as the source for task ingress and supply the task group ID for proxy egress. Outbound TCP 443 permits identity provider access across IPv4. No public HTTP or IPv6 ingress is granted.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
