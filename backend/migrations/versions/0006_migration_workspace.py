"""Persist migration drafts and immutable SQL revisions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_migration_workspace"
down_revision = "0005_investigations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "migration_drafts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("analysis_id", sa.Uuid(), sa.ForeignKey("risk_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("plan", JSONB(), nullable=False),
        sa.Column("events", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_migration_drafts_analysis_id", "migration_drafts", ["analysis_id"])
    op.create_table(
        "migration_versions",
        sa.Column("draft_id", sa.Uuid(), sa.ForeignKey("migration_drafts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("sql", sa.Text(), nullable=False),
        sa.Column("reviewed_rollback", sa.Text(), nullable=True),
        sa.Column("validation", JSONB(), nullable=True),
        sa.Column("sandbox", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("migration_versions")
    op.drop_table("migration_drafts")
