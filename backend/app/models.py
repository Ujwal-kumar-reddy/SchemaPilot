from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint("email = lower(email)", name="ck_users_email_lowercase"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserSession(Base):
    __tablename__ = "sessions"

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    hits: Mapped[int]
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(220))
    source: Mapped[str] = mapped_column(String(12))
    file_count: Mapped[int]
    total_bytes: Mapped[int] = mapped_column(BigInteger)
    github_full_name: Mapped[str | None] = mapped_column(String(220))
    github_commit: Mapped[str | None] = mapped_column(String(40))
    github_private: Mapped[bool | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RepositoryFile(Base):
    __tablename__ = "repository_files"
    __table_args__ = (UniqueConstraint("repository_id", "path", name="uq_repository_file_path"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    repository_id: Mapped[UUID] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(512))
    kind: Mapped[str] = mapped_column(String(24))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class GitHubGrant(Base):
    __tablename__ = "github_grants"

    session_digest: Mapped[str] = mapped_column(ForeignKey("sessions.token_digest", ondelete="CASCADE"), primary_key=True)
    id: Mapped[UUID]
    state_digest: Mapped[str | None] = mapped_column(String(64))
    verifier: Mapped[bytes | None]
    state_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    token: Mapped[bytes | None]
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SchemaSnapshot(Base):
    __tablename__ = "schema_snapshots"
    __table_args__ = (
        UniqueConstraint("repository_id", "fingerprint", name="uq_schema_snapshot_input"),
        Index("ix_schema_snapshots_repository_created", "repository_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    repository_id: Mapped[UUID] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(100))
    engine_version: Mapped[str] = mapped_column(String(90))
    fingerprint: Mapped[str] = mapped_column(String(64))
    table_count: Mapped[int]
    diagnostic_count: Mapped[int]
    document: Mapped[dict] = mapped_column(JSONB, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchemaComparison(Base):
    __tablename__ = "schema_comparisons"
    __table_args__ = (
        UniqueConstraint("before_id", "after_id", name="uq_schema_comparison_pair"),
        Index("ix_schema_comparisons_after_id", "after_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    before_id: Mapped[UUID] = mapped_column(ForeignKey("schema_snapshots.id", ondelete="CASCADE"))
    after_id: Mapped[UUID] = mapped_column(ForeignKey("schema_snapshots.id", ondelete="CASCADE"))
    finding_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RiskAnalysis(Base):
    __tablename__ = "risk_analyses"
    __table_args__ = (
        UniqueConstraint("before_id", "after_id", "engine_version", name="uq_risk_snapshot_pair"),
        CheckConstraint("before_id <> after_id", name="ck_risk_distinct_snapshots"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    before_id: Mapped[UUID] = mapped_column(ForeignKey("schema_snapshots.id", ondelete="CASCADE"))
    after_id: Mapped[UUID] = mapped_column(ForeignKey("schema_snapshots.id", ondelete="CASCADE"), index=True)
    engine_version: Mapped[str] = mapped_column(String(80))
    level: Mapped[str] = mapped_column(String(24))
    finding_count: Mapped[int]
    report: Mapped[dict] = mapped_column(JSONB, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (Index("ix_investigations_analysis_created", "analysis_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    analysis_id: Mapped[UUID] = mapped_column(ForeignKey("risk_analyses.id", ondelete="CASCADE"))
    finding_id: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report: Mapped[dict] = mapped_column(JSONB, deferred=True)


class MigrationDraft(Base):
    __tablename__ = "migration_drafts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    analysis_id: Mapped[UUID] = mapped_column(ForeignKey("risk_analyses.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    current_version: Mapped[int]
    plan: Mapped[dict] = mapped_column(JSONB, deferred=True)
    events: Mapped[list] = mapped_column(JSONB, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MigrationVersion(Base):
    __tablename__ = "migration_versions"

    draft_id: Mapped[UUID] = mapped_column(ForeignKey("migration_drafts.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    sql: Mapped[str] = mapped_column(Text, deferred=True)
    reviewed_rollback: Mapped[str | None] = mapped_column(Text, deferred=True)
    validation: Mapped[dict | None] = mapped_column(JSONB, deferred=True)
    sandbox: Mapped[dict | None] = mapped_column(JSONB, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
