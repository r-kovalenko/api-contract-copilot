terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
resource "aws_cognito_user_pool" "owner" {
  name                = "api-contract-copilot-staging-owner"
  deletion_protection = "ACTIVE"
  mfa_configuration   = "ON"
  software_token_mfa_configuration { enabled = true }
  admin_create_user_config { allow_admin_create_user_only = true }
  account_recovery_setting {
    recovery_mechanism {
      name     = "admin_only"
      priority = 1
    }
  }
  password_policy {
    minimum_length                   = 16
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 1
  }
}

output "pool_arn" { value = aws_cognito_user_pool.owner.arn }
output "pool_id" { value = aws_cognito_user_pool.owner.id }
