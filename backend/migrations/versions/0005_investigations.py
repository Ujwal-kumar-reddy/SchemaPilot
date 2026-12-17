"""Store consented migration investigations."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_investigations"
down_revision = "0004_risk"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "investigations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("analysis_id", sa.Uuid(), sa.ForeignKey("risk_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(100), nullable=True),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("report", JSONB(), nullable=False),
    )
    op.create_index("ix_investigations_analysis_created", "investigations", ["analysis_id", "created_at"])


def downgrade():
    op.drop_table("investigations")
