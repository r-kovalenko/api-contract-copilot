"""Exact project/session/principal-bound proposals and explicit decisions."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0011_approval_requests"
down_revision = "0010_clarifications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint(
        "uq_migration_plan_project_id", "migration_plans", ["project_id", "id"]
    )
    op.create_table(
        "approval_requests",
        sa.Column("session_id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("principal", sa.String(100), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_request_id", sa.Uuid()),
        sa.ForeignKeyConstraint(
            ["project_id", "session_id"], ["sessions.project_id", "sessions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "plan_id"],
            ["migration_plans.project_id", "migration_plans.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_approval_payload"),
        sa.CheckConstraint("length(digest) = 64", name="ck_approval_digest"),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected','expired')", name="ck_approval_status"
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_approval_expiry"),
        sa.CheckConstraint(
            "(status IN ('approved','rejected') AND decision_request_id IS NOT NULL "
            "AND decided_at IS NOT NULL) OR (status IN ('pending','expired') "
            "AND decision_request_id IS NULL AND decided_at IS NULL)",
            name="ck_approval_decision",
        ),
    )


def downgrade():
    op.drop_table("approval_requests")
    op.drop_constraint("uq_migration_plan_project_id", "migration_plans", type_="unique")
