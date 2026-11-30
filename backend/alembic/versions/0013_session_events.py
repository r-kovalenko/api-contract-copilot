"""Transactional ordered application events."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0013_session_events"
down_revision = "0012_migration_tasks"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "event_cursors",
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
    )
    op.create_table(
        "session_events",
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Uuid()),
        sa.Column("analysis_id", sa.Uuid()),
        sa.Column("principal", sa.String(100)),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"], ["sessions.project_id", "sessions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "analysis_id"],
            ["analysis_runs.project_id", "analysis_runs.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("sequence > 0", name="ck_event_sequence"),
        sa.CheckConstraint("jsonb_typeof(data) = 'object'", name="ck_event_data"),
        sa.CheckConstraint(
            "session_id IS NOT NULL OR analysis_id IS NOT NULL", name="ck_event_scope"
        ),
    )


def downgrade():
    op.drop_table("session_events")
    op.drop_table("event_cursors")
