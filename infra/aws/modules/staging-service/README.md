# Staging Fargate service

Supply an existing cluster, reviewed task revision, task security group, subnets and target group attached to an authenticated ALB listener. Make the caller depend on that listener. Private networking requires endpoints or NAT. Enable assign_public_ip only for reviewed public subnets with inbound access limited to the ALB.

The service permits one replacement task alongside the running task. Budget for overlap. Automatic rollback needs a previously completed deployment. Verify the final task revision and readiness separately before declaring success.

This child module is not connected to a deployment. For local checks run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans.
