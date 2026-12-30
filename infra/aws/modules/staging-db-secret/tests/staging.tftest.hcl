mock_provider "aws" {
  override_during = plan
}
run "separate_roles" {
  command = plan
  assert {
    condition     = length(aws_secretsmanager_secret.database) == 2 && aws_secretsmanager_secret.database["application"].name == "api-contract-copilot/staging/database/application" && aws_secretsmanager_secret.database["migration"].name == "api-contract-copilot/staging/database/migration"
    error_message = "Keep application and migration credentials distinct."
  }
}
run "recoverable_deletion" {
  command = plan
  assert {
    condition     = alltrue([for s in aws_secretsmanager_secret.database : s.recovery_window_in_days == 30])
    error_message = "Require a recovery window for both secrets."
  }
}