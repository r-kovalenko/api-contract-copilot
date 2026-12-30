# Staging ECS execution role

This module includes staging-execution-policy. Instantiate it once with the staging account, region and full application secret resource name including its generated suffix. Supply execution_role_arn only as executionRoleArn. Keep taskRoleArn separate. The caller must restrict iam:PassRole to the reviewed roles.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
