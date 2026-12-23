# Staging task execution policy

Attach the output policy ARN only to the ECS execution role. Supply the account, region and full application secret resource name including its generated suffix. Do not use an administrator secret. The policy covers the two staging ECR repositories and precreated CloudWatch groups under /ecs/api-contract-copilot-staging. Only registry login uses a global resource.

This assumes the default Secrets Manager encryption key. A customer-managed key requires separate reviewed decrypt permissions. The module does not create a role, trust policy or attachments.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
