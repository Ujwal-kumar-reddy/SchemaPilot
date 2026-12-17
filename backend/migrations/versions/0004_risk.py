"""Persist deterministic migration assessments."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_risk"
down_revision = "0003_schema"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "risk_analyses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("before_id", sa.Uuid(), sa.ForeignKey("schema_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("after_id", sa.Uuid(), sa.ForeignKey("schema_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("engine_version", sa.String(80), nullable=False),
        sa.Column("level", sa.String(24), nullable=False),
        sa.Column("finding_count", sa.Integer(), nullable=False),
        sa.Column("report", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("before_id", "after_id", "engine_version", name="uq_risk_snapshot_pair"),
        sa.CheckConstraint("before_id <> after_id", name="ck_risk_distinct_snapshots"),
    )
    op.create_index("ix_risk_analyses_after_id", "risk_analyses", ["after_id"])


def downgrade():
    op.drop_table("risk_analyses")
