"""Persist clarification requests, context and accepted answer receipts."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0010_clarifications"
down_revision = "0009_migration_plans"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "clarifications",
        sa.Column("session_id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("request", JSONB(), nullable=False),
        sa.Column("context", JSONB(), nullable=False),
        sa.Column("receipts", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"], ["sessions.project_id", "sessions.id"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("jsonb_typeof(request) = 'object'", name="ck_clarification_request"),
        sa.CheckConstraint("jsonb_typeof(context) = 'object'", name="ck_clarification_context"),
        sa.CheckConstraint("jsonb_typeof(receipts) = 'array'", name="ck_clarification_receipts"),
    )


def downgrade():
    op.drop_table("clarifications")
