"""Create repositories, source inventory, and session-scoped GitHub grants."""

from alembic import op
import sqlalchemy as sa

revision = "0002_ingestion"
down_revision = "0001_auth"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "repositories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(220), nullable=False),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        sa.Column("github_full_name", sa.String(220)),
        sa.Column("github_commit", sa.String(40)),
        sa.Column("github_private", sa.Boolean()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_repositories_user_id", "repositories", ["user_id"])
    op.create_table(
        "repository_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("repository_id", sa.Uuid(), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(512), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("repository_id", "path", name="uq_repository_file_path"),
    )
    op.create_table(
        "github_grants",
        sa.Column("session_digest", sa.String(64), sa.ForeignKey("sessions.token_digest", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("state_digest", sa.String(64)),
        sa.Column("verifier", sa.LargeBinary()),
        sa.Column("state_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("token", sa.LargeBinary()),
        sa.Column("token_expires_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("github_grants")
    op.drop_table("repository_files")
    op.drop_table("repositories")
