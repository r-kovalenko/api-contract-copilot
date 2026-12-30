mock_provider "aws" {
  override_during = plan
}
run "no_public_registration" {
  command = plan
  assert {
    condition     = aws_cognito_user_pool.owner.admin_create_user_config[0].allow_admin_create_user_only && aws_cognito_user_pool.owner.deletion_protection == "ACTIVE"
    error_message = "Require admin creation and deletion protection."
  }
}
run "mandatory_totp" {
  command = plan
  assert {
    condition     = aws_cognito_user_pool.owner.mfa_configuration == "ON" && aws_cognito_user_pool.owner.software_token_mfa_configuration[0].enabled && aws_cognito_user_pool.owner.password_policy[0].temporary_password_validity_days == 1
    error_message = "Require software MFA and short-lived temporary passwords."
  }
}
