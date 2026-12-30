# Staging CloudWatch notification topic

Use the staging provider account and region. Pass notification_topic_arn to CloudWatch alarms whose names start with api-contract-copilot-staging-. Alarms with other prefixes require a separate policy review. This topic does not grant EventBridge access.

Configure and confirm operator subscriptions separately to keep personal addresses out of state. Confirm delivery of both alarm and recovery messages in the staging exercise. No subscriptions are created here.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
