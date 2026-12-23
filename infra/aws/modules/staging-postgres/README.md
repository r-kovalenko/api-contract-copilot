# Staging PostgreSQL

Supply isolated subnets spanning two zones, a database security group, a regionally available PostgreSQL 17 minor with pgvector support and a unique final snapshot identifier. Subnet routing and zone placement must be verified by the caller.

RDS manages the admin password. Bootstrap pgvector and separate application and migration roles through an approved administrative step. Never use the admin identity in ECS. Deletion protection requires a deliberate configuration change before teardown. Retained backups and snapshots can continue to incur costs.

Standalone child module. Run `terraform init -backend=false`, `terraform validate` and `terraform test` here. Tests use mocked AWS plans. Review inputs and costs before connecting to a root stack.
