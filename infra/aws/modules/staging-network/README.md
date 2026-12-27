# Staging task and database security groups

Supply a VPC and the authenticated ALB security group. Configure ALB egress to the task separately. Attach only the task group to the colocated application containers and the database group to private RDS. No inbound port 8000 is required. Task HTTPS egress is open to IPv4 destinations for image pulls and AWS APIs. Narrow it to approved endpoints for isolated deployments.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
