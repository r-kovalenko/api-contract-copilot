"""Permit the bounded demo evidence operation in durable tool runs."""

import sqlalchemy as sa

from alembic import op

revision = "0014_mcp_tool_evidence"
down_revision = "0013_session_events"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_tool_run_operation", "tool_runs", type_="check")
    op.create_check_constraint(
        "ck_tool_run_operation",
        "tool_runs",
        "operation IN ('search_code', 'search_knowledge', 'gather_demo_evidence')",
    )


def downgrade():
    # Fail closed rather than delete recorded evidence to fit the older schema.
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM tool_runs WHERE operation = 'gather_demo_evidence')")
    ):
        raise RuntimeError(
            "Archive MCP tool runs before downgrading; evidence is not deleted automatically"
        )
    op.drop_constraint("ck_tool_run_operation", "tool_runs", type_="check")
    op.create_check_constraint(
        "ck_tool_run_operation", "tool_runs", "operation IN ('search_code', 'search_knowledge')"
    )
