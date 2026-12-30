# Staging deployment failure notification

Use the exact long-format service ARN with the ECS deployment circuit breaker enabled. Supply an existing SNS topic with confirmed subscriptions and permission for EventBridge publication. This module does not replace the topic policy. Verify delivery in a controlled staging failure drill.

The fixed message omits raw event details. Check the ECS service events, task revision and target health to confirm rollback. A failed replacement can leave the previous service healthy, so this signal complements load balancer alarms.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
