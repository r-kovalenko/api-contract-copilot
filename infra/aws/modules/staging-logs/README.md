# Staging application logs

Use log_groups by component for ECS awslogs-group with the selected region and a stream prefix. Scope task execution permissions for CreateLogStream and PutLogEvents to the corresponding stream_arns. No role grants are made here.

The default seven-day window is for synthetic staging diagnostics. Redact sensitive data before emission and preserve sanitized release evidence separately. Review retention and ingestion costs before enabling.

This child module is not connected to a deployment. For local checks run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans.
