# Staging ECS cluster

Pass cluster_arn to the Fargate service and cluster_name to monitoring. Container Insights defaults to disabled pending a cost review. Set enable_container_insights only after approving monitoring charges. The cluster creates no tasks or EC2 capacity and grants no ECS Exec access.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
