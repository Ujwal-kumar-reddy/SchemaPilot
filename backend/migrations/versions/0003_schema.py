"""Store versioned schema snapshots."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_schema"
down_revision = "0002_ingestion"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "schema_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("repository_id", sa.Uuid(), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("engine_version", sa.String(90), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("table_count", sa.Integer(), nullable=False),
        sa.Column("diagnostic_count", sa.Integer(), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("repository_id", "fingerprint", name="uq_schema_snapshot_input"),
    )
    op.create_index("ix_schema_snapshots_repository_created", "schema_snapshots", ["repository_id", "created_at"])


def downgrade():
    op.drop_table("schema_snapshots")
