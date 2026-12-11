"""Nullable trace correlation for existing and new saved evidence."""

import sqlalchemy as sa

from alembic import op

revision = "0015_trace_correlation"
down_revision = "0014_mcp_tool_evidence"
branch_labels = None
depends_on = None
TABLES = ("analysis_runs", "tool_runs", "workflow_executions", "session_events")


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("trace_id", sa.String(32), nullable=True))


def downgrade():
    for table in reversed(TABLES):
        op.drop_column(table, "trace_id")
