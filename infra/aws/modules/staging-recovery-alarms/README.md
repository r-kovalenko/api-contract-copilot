# Staging target recovery alarms

Use the ALB and target group arn_suffix outputs and an existing SNS topic with confirmed subscribers and permission for CloudWatch to publish. Both alarms evaluate two consecutive one-minute periods. The health alarm flags zero healthy targets or missing health data. The error alarm flags one or more target 5xx responses in each period. It covers all target paths.

Expect alerts during planned shutdowns. Validate both alarm and recovery delivery in the staging drill. No automatic deployment or rollback action is attached.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
