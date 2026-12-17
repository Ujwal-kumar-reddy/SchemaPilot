from uuid import UUID

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session, load_only

from ..models import Repository, RepositoryFile, User
from ..settings import Settings
from .inventory import SourceFile
from .schemas import InventoryFile, RepositorySummary
from .storage import build_record
from .validation import reject


def owner_repository(db: Session, owner: UUID, repository: UUID) -> Repository:
    result = db.scalar(select(Repository).where(Repository.id == repository, Repository.user_id == owner))
    if result is None:
        reject("repository_not_found", "Repository not found.", 404)
    return result


def list_repositories(engine: Engine, owner: UUID) -> list[RepositorySummary]:
    with Session(engine) as db:
        rows = db.scalars(select(Repository).where(Repository.user_id == owner).order_by(Repository.created_at.desc(), Repository.id))
        return [RepositorySummary.model_validate(row) for row in rows]


def list_files(engine: Engine, owner: UUID, repository: UUID) -> list[InventoryFile]:
    with Session(engine) as db:
        owner_repository(db, owner, repository)
        rows = db.scalars(
            select(RepositoryFile)
            .join(Repository, RepositoryFile.repository_id == Repository.id)
            .where(RepositoryFile.repository_id == repository, Repository.user_id == owner)
            .options(load_only(
                RepositoryFile.id, RepositoryFile.path, RepositoryFile.kind, RepositoryFile.size, RepositoryFile.sha256,
            ))
            .order_by(RepositoryFile.path)
        )
        return [InventoryFile.model_validate(row) for row in rows]


def save_repository(
    engine: Engine, settings: Settings, owner: UUID, name: str, source: str, files: list[SourceFile],
    *, github_full_name: str | None = None, github_commit: str | None = None, github_private: bool | None = None,
) -> RepositorySummary:
    size = sum(len(file.payload) for file in files)
    with Session(engine) as db, db.begin():
        if db.scalar(select(User.id).where(User.id == owner).with_for_update()) is None:
            reject("session_required", "Sign in to continue.", 401)
        used = db.execute(
            select(func.count(Repository.id), func.coalesce(func.sum(Repository.total_bytes), 0))
            .where(Repository.user_id == owner, Repository.source != "demo")
        ).one()
        if used[0] >= settings.ingest_user_max_repositories or used[1] + size > settings.ingest_user_max_bytes:
            reject("repository_quota", "Your repository storage limit has been reached. Delete an import and try again.", 409)
        repository = Repository(
            user_id=owner, name=name, source=source, file_count=len(files), total_bytes=size,
            github_full_name=github_full_name, github_commit=github_commit, github_private=github_private,
        )
        db.add(repository)
        db.flush()
        for file in files:
            row = build_record(file)
            row.repository_id = repository.id
            db.add(row)
        result = RepositorySummary.model_validate(repository)
    return result


def delete_repository(engine: Engine, owner: UUID, repository: UUID) -> None:
    with Session(engine) as db, db.begin():
        deleted = db.scalar(
            delete(Repository).where(Repository.id == repository, Repository.user_id == owner).returning(Repository.id)
        )
        if deleted is None:
            reject("repository_not_found", "Repository not found.", 404)
