mock_provider "aws" {
  override_during = plan
}
variables {
  private_subnet_ids         = ["subnet-01234567", "subnet-12345678"]
  database_security_group_id = "sg-01234567"
  postgres_version           = "17.4"
  final_snapshot_identifier  = "demo-final"
}
run "protected_backups" {
  command = plan
  assert {
    condition     = aws_db_instance.app.storage_encrypted && !aws_db_instance.app.publicly_accessible && aws_db_instance.app.manage_master_user_password && aws_db_instance.app.backup_retention_period == 7 && aws_db_instance.app.deletion_protection && !aws_db_instance.app.skip_final_snapshot && !aws_db_instance.app.delete_automated_backups
    error_message = "Keep the database private and preserve recovery evidence."
  }
}
run "reject_single_subnet" {
  command = plan
  variables { private_subnet_ids = ["subnet-01234567"] }
  expect_failures = [var.private_subnet_ids]
}
run "reject_unpinned_major" {
  command = plan
  variables { postgres_version = "17" }
  expect_failures = [var.postgres_version]
}
