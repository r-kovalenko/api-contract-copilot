terraform {
  required_version = "= 1.17.3"
  required_providers {
    aws = { source = "hashicorp/aws", version = "= 6.75.0" }
  }
}
variable "private_subnet_ids" {
  type = set(string)
  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "Supply isolated subnets in at least two availability zones."
  }
}
variable "database_security_group_id" { type = string }
variable "postgres_version" {
  type = string
  validation {
    condition     = can(regex("^17[.][0-9]+$", var.postgres_version))
    error_message = "Choose a reviewed PostgreSQL 17 minor version."
  }
}
variable "final_snapshot_identifier" { type = string }
resource "aws_db_subnet_group" "private" {
  name_prefix = "copilot-staging-"
  subnet_ids  = var.private_subnet_ids
}
resource "aws_db_instance" "app" {
  identifier                  = "api-contract-copilot-staging"
  engine                      = "postgres"
  engine_version              = var.postgres_version
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  publicly_accessible         = false
  db_subnet_group_name        = aws_db_subnet_group.private.name
  vpc_security_group_ids      = [var.database_security_group_id]
  username                    = "copilot_admin"
  manage_master_user_password = true
  backup_retention_period     = 7
  delete_automated_backups    = false
  deletion_protection         = true
  skip_final_snapshot         = false
  final_snapshot_identifier   = var.final_snapshot_identifier
  copy_tags_to_snapshot       = true
}
output "endpoint" { value = aws_db_instance.app.address }
