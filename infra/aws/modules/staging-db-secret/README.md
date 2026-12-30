# Staging database secret references

This creates two empty Secrets Manager entries. Populate them outside Terraform with separate database URLs for the restricted application and migration users. Never use the RDS administrator password. Do not put values in variables, outputs or state.

Give the application execution role read access only to application_secret_arn. Use migration_secret_arn only for the migration task. Confirm both have a current version before launching tasks. Refresh running tasks after rotation. Scheduled deletion reserves the names during the 30-day recovery period.

Standalone child module. Use terraform init -backend=false, terraform validate and terraform test here. Tests use mocked AWS plans. Review inputs and costs before connecting a root stack.
