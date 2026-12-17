from datetime import UTC, datetime, timedelta

from sqlalchemy import Integer, String, and_, cast, func, literal, or_, select, union_all
from sqlalchemy.orm import Session, aliased

from ..ingestion.repositories import owner_repository
from ..models import Investigation, MigrationDraft, MigrationVersion, Repository, RiskAnalysis, SchemaComparison, SchemaSnapshot
from ..risk.schema import SeverityCounts

SEVERITIES = tuple(SeverityCounts.model_fields)
SANDBOX_STATUSES = ("passed", "failed", "unavailable", "cleanup_failed")


def analytics(engine, owner, days, repository, severity, include_demo, kind, offset):
    cutoff = datetime.now(UTC) - timedelta(days=days) if days else None
    with Session(engine) as db:
        if repository:
            source = owner_repository(db, owner, repository).source
            include_demo = include_demo or source == "demo"
        options = db.execute(select(Repository.id, Repository.name, Repository.source)
                             .where(Repository.user_id == owner).order_by(Repository.name, Repository.id)).mappings().all()

        def recent(column):
            return [column >= cutoff] if cutoff else []

        def scope(repo):
            filters = [repo.user_id == owner]
            return filters if include_demo else [*filters, repo.source != "demo"]

        def one_repo(repo):
            return [repo.id == repository] if repository else []

        def pairs(model, *columns):
            before, after = aliased(SchemaSnapshot), aliased(SchemaSnapshot)
            old, new = aliased(Repository), aliased(Repository)
            query = select(*columns, before.label.label("before_name"), after.label.label("after_name"),
                           before.repository_id.label("before_repo"), after.repository_id.label("after_repo"))
            query = query.select_from(model).join(before, before.id == model.before_id).join(after, after.id == model.after_id)
            query = query.join(old, old.id == before.repository_id).join(new, new.id == after.repository_id)
            filters = [*scope(old), *scope(new)]
            if repository:
                filters.append(or_(old.id == repository, new.id == repository))
            return query.where(*filters)

        repo = select(Repository.id, Repository.name, Repository.source, Repository.created_at).where(
            *scope(Repository), *one_repo(Repository), *recent(Repository.created_at),
        ).cte("visible_repositories")
        snapshots = select(SchemaSnapshot.id, SchemaSnapshot.repository_id, SchemaSnapshot.label, SchemaSnapshot.created_at).join(
            Repository, Repository.id == SchemaSnapshot.repository_id,
        ).where(*scope(Repository), *one_repo(Repository), *recent(SchemaSnapshot.created_at)).cte("visible_snapshots")
        comparisons = pairs(SchemaComparison, SchemaComparison.id, SchemaComparison.created_at, SchemaComparison.before_id,
                            SchemaComparison.after_id).where(*recent(SchemaComparison.created_at)).cte("visible_comparisons")
        count_columns = [func.coalesce(cast(RiskAnalysis.report["summary"]["severity_counts"][level].astext, Integer), 0).label(level)
                         for level in SEVERITIES]
        risk = pairs(RiskAnalysis, RiskAnalysis.id, RiskAnalysis.created_at, RiskAnalysis.level, *count_columns).cte("owner_risk")
        severity_filter = [risk.c[severity] > 0] if severity else []
        assessments = select(risk).where(*severity_filter, *recent(risk.c.created_at)).cte("visible_assessments")
        drafts = select(MigrationDraft.id, MigrationDraft.analysis_id, MigrationDraft.created_at, MigrationDraft.status,
                        MigrationVersion.validation["status"].astext.label("validation"),
                        MigrationVersion.sandbox["status"].astext.label("sandbox"),
                        risk.c.before_name, risk.c.after_name).join(
            risk, risk.c.id == MigrationDraft.analysis_id,
        ).join(MigrationVersion, and_(MigrationVersion.draft_id == MigrationDraft.id,
                                     MigrationVersion.version == MigrationDraft.current_version)).where(
            *severity_filter, *recent(MigrationDraft.created_at),
        ).cte("visible_drafts")
        investigations = select(Investigation.id, Investigation.analysis_id, Investigation.created_at, Investigation.model,
                                risk.c.before_name, risk.c.after_name).join(risk, risk.c.id == Investigation.analysis_id).where(
            *severity_filter, *recent(Investigation.created_at), Investigation.report["status"].astext.is_distinct_from("failed"),
        ).cte("visible_investigations")

        def count(source, condition=None):
            query = select(func.count()).select_from(source)
            return query.where(condition).scalar_subquery() if condition is not None else query.scalar_subquery()

        sources = {"repository": repo, "snapshot": snapshots, "comparison": comparisons, "assessment": assessments,
                   "migration": drafts, "investigation": investigations}
        totals = db.execute(select(
            *(count(source).label(key) for key, source in sources.items()),
            count(drafts, drafts.c.validation == "passed").label("validated"),
            *(count(drafts, drafts.c.sandbox == status).label(status) for status in SANDBOX_STATUSES),
        )).mappings().one()
        severity_totals = db.execute(select(*(
            func.coalesce(func.sum(assessments.c[level]), 0).label(level) for level in SEVERITIES
        ))).mappings().one()

        def activity(type_, source, title, detail=None, repo_id=None, before=None, after=None, analysis=None):
            return select(literal(type_).label("kind"), cast(source.c.id, String).label("id"), source.c.created_at,
                          title.label("title"), (literal("") if detail is None else detail).label("detail"),
                          (literal("") if repo_id is None else cast(repo_id, String)).label("repository_id"),
                          (literal("") if before is None else cast(before, String)).label("before_id"),
                          (literal("") if after is None else cast(after, String)).label("after_id"),
                          (literal("") if analysis is None else cast(analysis, String)).label("analysis_id"))

        def pair_name(source):
            return source.c.before_name + " → " + source.c.after_name

        events = union_all(
            activity("repository", repo, repo.c.name, repo.c.source, repo.c.id),
            activity("snapshot", snapshots, snapshots.c.label, repo_id=snapshots.c.repository_id),
            activity("comparison", comparisons, pair_name(comparisons), repo_id=comparisons.c.after_repo,
                     before=comparisons.c.before_id, after=comparisons.c.after_id),
            activity("assessment", assessments, pair_name(assessments), assessments.c.level, analysis=assessments.c.id),
            activity("migration", drafts, pair_name(drafts), drafts.c.status, analysis=drafts.c.analysis_id),
            activity("investigation", investigations, pair_name(investigations), investigations.c.model,
                     analysis=investigations.c.analysis_id),
        ).subquery()
        query = select(events).order_by(events.c.created_at.desc(), events.c.kind, events.c.id)
        if kind == "validated":
            query = query.where(events.c.kind == "migration", events.c.id.in_(
                select(cast(drafts.c.id, String)).where(drafts.c.validation == "passed")))
        elif kind == "sandbox":
            query = query.where(events.c.kind == "migration", events.c.id.in_(
                select(cast(drafts.c.id, String)).where(drafts.c.sandbox.in_(SANDBOX_STATUSES))))
        elif kind:
            query = query.where(events.c.kind == kind)
        rows = db.execute(query.offset(offset).limit(21)).mappings().all()
        return {"repositories": list(options), "counts": {key: totals[key] for key in (*sources, "validated")},
                "severity": dict(severity_totals), "sandbox": {status: totals[status] for status in SANDBOX_STATUSES},
                "activity": rows[:20], "next_offset": offset + 20 if len(rows) > 20 else None}
