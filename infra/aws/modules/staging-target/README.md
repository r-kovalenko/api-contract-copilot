# Staging target group

Supply the staging VPC ID. Connect target_group_arn to the authenticated HTTPS listener and the ECS frontend on port 8080. Restrict task ingress to the ALB security group. The probe uses backend readiness through Nginx and accepts only HTTP 200. No listener or public endpoint is created here.

This child module is not connected to a deployment. For local checks run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans.
