from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RepositorySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    source: Literal["sql", "zip", "github", "demo"]
    status: Literal["ready"] = "ready"
    file_count: int
    total_bytes: int
    created_at: datetime
    github_full_name: str | None
    github_commit: str | None
    github_private: bool | None


class InventoryFile(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    path: str
    kind: Literal["sql", "alembic", "sqlalchemy", "configuration", "schema_document"]
    size: int
    sha256: str


class GitHubRepository(BaseModel):
    id: int
    full_name: str
    private: bool


class GitHubImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repository_id: Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
    allow_private: Annotated[bool, Field(strict=True)] = False


class GitHubCallback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]
    code: Annotated[str, Field(min_length=1, max_length=512, pattern=r"^[A-Za-z0-9_.-]+$")]


class GitHubConnection(BaseModel):
    configured: bool
    connected: bool


class IngestOptions(BaseModel):
    sql_bytes: int
    zip_bytes: int
