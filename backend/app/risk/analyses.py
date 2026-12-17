from datetime import UTC
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from ..ingestion.validation import reject
from ..intelligence.schema import SchemaDocument
from ..intelligence.snapshots import own_snapshot
from ..models import Repository, RiskAnalysis, SchemaSnapshot
from .engine import assess
from .schema import AnalysisDetails, AnalysisOverview, AnalysisPage, Assessment, ENGINE_VERSION, SnapshotLabel

MAX_PER_REPOSITORY = 80
MAX_REPORT_BYTES = 12 * 1024 * 1024


def rows_for(owner):
    before, after = aliased(SchemaSnapshot), aliased(SchemaSnapshot)
    old_repo, new_repo = aliased(Repository), aliased(Repository)
    return (
        select(RiskAnalysis, before.repository_id, old_repo.name, before.label,
               after.repository_id, new_repo.name, after.label)
        .join(before, before.id == RiskAnalysis.before_id)
        .join(after, after.id == RiskAnalysis.after_id)
        .join(old_repo, old_repo.id == before.repository_id)
        .join(new_repo, new_repo.id == after.repository_id)
        .where(old_repo.user_id == owner, new_repo.user_id == owner)
    )


def overview(result):
    row, before_repo, before_name, before_label, after_repo, after_name, after_label = result
    return AnalysisOverview(
        id=row.id, engine_version=row.engine_version, created_at=row.created_at.astimezone(UTC),
        before=SnapshotLabel(id=row.before_id, repository_id=before_repo, repository_name=before_name, label=before_label),
        after=SnapshotLabel(id=row.after_id, repository_id=after_repo, repository_name=after_name, label=after_label),
        assessment=row.level, total_findings=row.finding_count,
    )


def detail(result, report):
    return AnalysisDetails(**overview(result).model_dump(), summary=report.summary, features=report.features)


def load_analysis(engine, owner, analysis):
    with Session(engine) as db:
        result = db.execute(rows_for(owner).where(RiskAnalysis.id == analysis)).one_or_none()
        if result is None:
            reject("analysis_not_found", "Analysis not found.", 404)
        report = Assessment.model_validate(result[0].report)
        return detail(result, report), report


def history(engine, owner, offset, limit):
    with Session(engine) as db:
        items = db.execute(rows_for(owner).order_by(RiskAnalysis.created_at.desc(), RiskAnalysis.id)
                           .offset(offset).limit(limit + 1)).all()
        return AnalysisPage(items=[overview(row) for row in items[:limit]],
                            next_offset=offset + limit if len(items) > limit else None)


def pair_filter(before, after):
    return (RiskAnalysis.before_id == before, RiskAnalysis.after_id == after, RiskAnalysis.engine_version == ENGINE_VERSION)


def create_analysis(engine, owner, before, after):
    if before == after:
        reject("identical_snapshots", "Choose two different snapshots for a migration analysis.")
    with Session(engine) as db:
        old, _ = own_snapshot(db, owner, before)
        new, _ = own_snapshot(db, owner, after)
        cached = db.execute(rows_for(owner).where(*pair_filter(before, after))).one_or_none()
        if cached is not None:
            return detail(cached, Assessment.model_validate(cached[0].report))
        old_doc = SchemaDocument.model_validate(old.document)
        new_doc = SchemaDocument.model_validate(new.document)
        if old_doc.dialect != "postgres" or new_doc.dialect != "postgres":
            reject("invalid_dialect", "Migration risk analysis supports PostgreSQL snapshots.")
        repository = new.repository_id

    result = assess(old_doc, new_doc)
    payload = result.model_dump_json()
    if len(payload.encode()) > MAX_REPORT_BYTES:
        reject("analysis_too_large", "The report exceeds the stored analysis limit.", 413)
    with Session(engine) as db, db.begin():
        owned = db.scalar(select(Repository.id).where(Repository.id == repository, Repository.user_id == owner).with_for_update())
        if owned is None:
            reject("snapshot_not_found", "Snapshot not found.", 404)
        # Lock both snapshot rows in stable order so deletion cannot race the insert.
        for snapshot in sorted((before, after)):
            own_snapshot(db, owner, snapshot)
            if db.scalar(select(SchemaSnapshot.id).where(SchemaSnapshot.id == snapshot).with_for_update(read=True)) is None:
                reject("snapshot_not_found", "Snapshot not found.", 404)
        cached = db.execute(rows_for(owner).where(*pair_filter(before, after))).one_or_none()
        if cached is not None:
            return detail(cached, Assessment.model_validate(cached[0].report))
        used = db.scalar(select(func.count(RiskAnalysis.id)).join(
            SchemaSnapshot, SchemaSnapshot.id == RiskAnalysis.after_id,
        ).where(SchemaSnapshot.repository_id == repository))
        if used >= MAX_PER_REPOSITORY:
            reject("analysis_quota", "This repository has reached its saved analysis limit.", 409)
        row = RiskAnalysis(
            before_id=before, after_id=after, engine_version=ENGINE_VERSION,
            level=result.summary.assessment, finding_count=result.summary.total_findings,
            report=result.model_dump(mode="json"),
        )
        db.add(row)
        db.flush()
        saved = db.execute(rows_for(owner).where(RiskAnalysis.id == row.id)).one()
        return detail(saved, result)
