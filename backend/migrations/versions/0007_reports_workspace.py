"""Persist completed schema comparisons for owner-scoped activity."""
import sqlalchemy as sa
from alembic import op

revision = "0007_reports_workspace"
down_revision = "0006_migration_workspace"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "schema_comparisons",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("before_id", sa.Uuid(), sa.ForeignKey("schema_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("after_id", sa.Uuid(), sa.ForeignKey("schema_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("before_id", "after_id", name="uq_schema_comparison_pair"),
    )
    op.create_index("ix_schema_comparisons_after_id", "schema_comparisons", ["after_id"])


def downgrade():
    op.drop_index("ix_schema_comparisons_after_id", table_name="schema_comparisons")
    op.drop_table("schema_comparisons")
