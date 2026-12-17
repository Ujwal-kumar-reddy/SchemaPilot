from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..ingestion.validation import reject
from ..models import Repository, SchemaComparison, SchemaSnapshot


def remember(engine, owner, before, after, count):
    if before == after:
        return
    with Session(engine) as db, db.begin():
        # Serialize the per-target quota and lock source rows against deletion.
        target_repository = db.scalar(select(Repository.id).join(
            SchemaSnapshot, SchemaSnapshot.repository_id == Repository.id,
        ).where(SchemaSnapshot.id == after, Repository.user_id == owner).with_for_update(of=Repository))
        ids = set(db.scalars(select(SchemaSnapshot.id).join(Repository).where(
            SchemaSnapshot.id.in_([before, after]), Repository.user_id == owner,
        ).order_by(SchemaSnapshot.id).with_for_update(read=True, of=SchemaSnapshot)))
        if target_repository is None or ids != {before, after}:
            reject("snapshot_not_found", "Snapshot not found.", 404)
        saved_count = db.scalar(select(func.count()).select_from(SchemaComparison).join(
            SchemaSnapshot, SchemaSnapshot.id == SchemaComparison.after_id,
        ).where(SchemaSnapshot.repository_id == target_repository))
        if saved_count < 300:
            db.execute(insert(SchemaComparison).values(before_id=before, after_id=after, finding_count=count)
                       .on_conflict_do_nothing(constraint="uq_schema_comparison_pair"))
