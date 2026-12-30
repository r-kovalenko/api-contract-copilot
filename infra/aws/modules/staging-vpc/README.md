# Staging VPC

Choose an unused 10.x.0.0/16 and two distinct availability zones. Keep their order stable. The first two /24s serve the ALB and Fargate. Only these subnets route through the Internet gateway. Enable the service public IP explicitly for the no-NAT design and restrict inbound traffic to the ALB group.

Use private_subnet_ids for RDS only. Their separate route table has no default route. This module creates no NAT gateway or database.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
