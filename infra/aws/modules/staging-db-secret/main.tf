terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
resource "aws_secretsmanager_secret" "database" {
  for_each                = toset(["application", "migration"])
  name                    = "api-contract-copilot/staging/database/${each.key}"
  description             = "PostgreSQL URL for the staging ${each.key} role"
  recovery_window_in_days = 30
  tags                    = { Environment = "staging", Purpose = each.key }
}
output "application_secret_arn" { value = aws_secretsmanager_secret.database["application"].arn }
output "migration_secret_arn" { value = aws_secretsmanager_secret.database["migration"].arn }
