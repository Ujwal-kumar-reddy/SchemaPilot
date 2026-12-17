from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from ..ingestion.repositories import owner_repository
from ..ingestion.validation import reject
from ..models import Repository, RepositoryFile, SchemaSnapshot
from .extract import InputFile, MAX_FILE_BYTES, MAX_TOTAL_BYTES, SOURCE_KINDS, VERSION, extract_schema
from .schema import ExtractionRequest, ExtractionResponse, SchemaDocument, SnapshotDetails, SnapshotPage, SnapshotSummary

MAX_SNAPSHOTS_PER_REPOSITORY = 60


def summary(row, repository_name):
    return SnapshotSummary(
        id=row.id, repository_id=row.repository_id, repository_name=repository_name, label=row.label,
        engine_version=row.engine_version, created_at=row.created_at,
        table_count=row.table_count, diagnostic_count=row.diagnostic_count,
    )


def details(row, repository_name):
    return SnapshotDetails(
        **summary(row, repository_name).model_dump(), document=SchemaDocument.model_validate(row.document),
    )


def own_snapshot(db, owner, snapshot):
    result = db.execute(
        select(SchemaSnapshot, Repository.name)
        .join(Repository, SchemaSnapshot.repository_id == Repository.id)
        .where(SchemaSnapshot.id == snapshot, Repository.user_id == owner)
    ).one_or_none()
    if result is None:
        reject("snapshot_not_found", "Snapshot not found.", 404)
    return result


def get_snapshot(engine, owner, snapshot):
    with Session(engine) as db:
        row, repository = own_snapshot(db, owner, snapshot)
        return details(row, repository)


def get_pair(engine, owner, before, after):
    with Session(engine) as db:
        old, _ = own_snapshot(db, owner, before)
        new, _ = own_snapshot(db, owner, after)
        return SchemaDocument.model_validate(old.document), SchemaDocument.model_validate(new.document)


def list_snapshots(engine, owner, repository, offset, limit):
    with Session(engine) as db:
        statement = (
            select(SchemaSnapshot, Repository.name).join(Repository, SchemaSnapshot.repository_id == Repository.id)
            .where(Repository.user_id == owner)
        )
        if repository is not None:
            owner_repository(db, owner, repository)
            statement = statement.where(Repository.id == repository)
        rows = db.execute(
            statement.order_by(SchemaSnapshot.created_at.desc(), SchemaSnapshot.id).offset(offset).limit(limit + 1)
        ).all()
        return SnapshotPage(
            items=[summary(row, name) for row, name in rows[:limit]],
            next_offset=offset + limit if len(rows) > limit else None,
        )


def cached(db, repository, fingerprint):
    return db.scalar(select(SchemaSnapshot).where(
        SchemaSnapshot.repository_id == repository, SchemaSnapshot.fingerprint == fingerprint,
    ))


def create_snapshot(engine: Engine, owner: UUID, repository: UUID, request: ExtractionRequest) -> ExtractionResponse:
    if len(set(request.file_ids)) != len(request.file_ids):
        reject("duplicate_source", "Select each source file only once.")
    with Session(engine) as db:
        repo = owner_repository(db, owner, repository)
        metadata = {row.id: row for row in db.execute(
            select(RepositoryFile.id, RepositoryFile.path, RepositoryFile.kind, RepositoryFile.size, RepositoryFile.sha256)
            .where(RepositoryFile.repository_id == repository, RepositoryFile.id.in_(request.file_ids))
        )}
        if len(metadata) != len(request.file_ids):
            reject("source_not_found", "At least one selected source file is unavailable.", 404)
        if any(row.kind not in SOURCE_KINDS for row in metadata.values()):
            reject("unsupported_source", "Choose SQL or statically discoverable SQLAlchemy source files.")
        if sum(row.size for row in metadata.values()) > MAX_TOTAL_BYTES or any(row.size > MAX_FILE_BYTES for row in metadata.values()):
            reject("source_limit", "Use source files up to 512 KiB each and 2 MiB total.", 413)
        cache_key = json.dumps([VERSION, request.dialect, [(str(key), metadata[key].sha256) for key in request.file_ids]])
        fingerprint = sha256(cache_key.encode()).hexdigest()
        existing = cached(db, repository, fingerprint)
        if existing is not None:
            return ExtractionResponse(snapshot=details(existing, repo.name), reused=True)
        contents = dict(db.execute(
            select(RepositoryFile.id, RepositoryFile.content)
            .where(RepositoryFile.repository_id == repository, RepositoryFile.id.in_(request.file_ids))
        ).all())
        if len(contents) != len(metadata):
            reject("source_not_found", "At least one selected source file is unavailable.", 404)
        files = [InputFile(key, metadata[key].path, metadata[key].kind, contents[key]) for key in request.file_ids]

    document = extract_schema(files)
    with Session(engine) as db, db.begin():
        repo = db.scalar(select(Repository).where(
            Repository.id == repository, Repository.user_id == owner,
        ).with_for_update())
        if repo is None:
            reject("repository_not_found", "Repository not found.", 404)
        existing = cached(db, repository, fingerprint)
        if existing is not None:
            return ExtractionResponse(snapshot=details(existing, repo.name), reused=True)
        count = db.scalar(select(func.count(SchemaSnapshot.id)).where(SchemaSnapshot.repository_id == repository))
        if count >= MAX_SNAPSHOTS_PER_REPOSITORY:
            reject("snapshot_quota", "This repository has reached its snapshot limit.", 409)
        row = SchemaSnapshot(
            repository_id=repository, label=request.label, engine_version=VERSION, fingerprint=fingerprint,
            table_count=len(document.tables), diagnostic_count=len(document.diagnostics),
            document=document.model_dump(mode="json"),
        )
        db.add(row)
        db.flush()
        return ExtractionResponse(snapshot=details(row, repo.name), reused=False)
