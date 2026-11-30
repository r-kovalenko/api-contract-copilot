"""Atomic internal migration tasks and approval consumption."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0012_migration_tasks"
down_revision = "0011_approval_requests"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("approval_requests", sa.Column("consumed_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint(
        "uq_approval_project_session", "approval_requests", ["project_id", "session_id"]
    )
    op.create_check_constraint(
        "ck_approval_consumed", "approval_requests", "consumed_at IS NULL OR status = 'approved'"
    )
    op.create_table(
        "migration_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("principal", sa.String(100), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"],
            ["approval_requests.project_id", "approval_requests.session_id"],
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("session_id", name="uq_task_approval"),
        sa.UniqueConstraint("idempotency_key", name="uq_task_idempotency"),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_task_payload"),
        sa.CheckConstraint("length(digest) = 64", name="ck_task_digest"),
    )


def downgrade():
    op.drop_table("migration_tasks")
    op.drop_constraint("ck_approval_consumed", "approval_requests", type_="check")
    op.drop_constraint("uq_approval_project_session", "approval_requests", type_="unique")
    op.drop_column("approval_requests", "consumed_at")
