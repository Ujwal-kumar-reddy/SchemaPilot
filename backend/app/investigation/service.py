from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..auth.rate_limit import enforce_limits
from ..ingestion.validation import reject
from ..intelligence.compare import compare_schemas
from ..intelligence.snapshots import get_pair
from ..models import Investigation, RiskAnalysis
from ..risk.analyses import load_analysis, rows_for
from .evidence import build_context, validate_grounding, validation_queries
from .schema import InvestigationReport, InvestigationSummary

MAX_SAVED = 20
MAX_REPORT = 100_000
FAILURE_STATUS = Investigation.report["status"].astext


def authorize(db, owner, analysis_id):
    allowed = rows_for(owner).with_only_columns(RiskAnalysis.id).where(RiskAnalysis.id == analysis_id)
    if db.scalar(allowed) is None:
        reject("analysis_not_found", "Analysis not found.", 404)


def load_report(db, analysis_id, report_id):
    saved = db.scalar(select(Investigation).where(Investigation.analysis_id == analysis_id,
                                                  Investigation.id == report_id))
    if saved is None or saved.report.get("status") == "failed":
        reject("investigation_not_found", "Investigation not found.", 404)
    return InvestigationReport.model_validate(saved.report)


def get_report(engine, owner, analysis_id, report_id):
    with Session(engine) as db:
        authorize(db, owner, analysis_id)
        return load_report(db, analysis_id, report_id)


def history(engine, owner, analysis_id):
    with Session(engine) as db:
        authorize(db, owner, analysis_id)
        rows = db.execute(select(Investigation, Investigation.report["draft_id"].astext,
                                 Investigation.report["draft_version"].astext, FAILURE_STATUS)
                          .where(Investigation.analysis_id == analysis_id)
                          .order_by(Investigation.created_at.desc(), Investigation.id).limit(2 * MAX_SAVED))
        return [InvestigationSummary(id=row.id, created_at=row.created_at, finding_id=row.finding_id,
                                     model=row.model, draft_id=draft_id, draft_version=draft_version,
                                     status="failed" if status == "failed" else "completed")
                for row, draft_id, draft_version, status in rows]


def ensure_capacity(db, analysis_id):
    count = db.scalar(select(func.count(Investigation.id)).where(
        Investigation.analysis_id == analysis_id, FAILURE_STATUS.is_distinct_from("failed"),
    ))
    if count >= MAX_SAVED:
        reject("investigation_quota", "This assessment has reached its saved investigation limit.", 409)


def prepare(engine, owner, analysis_id, request, store, registry, user_limit):
    details, report = load_analysis(engine, owner, analysis_id)
    selected = next((finding for finding in report.findings if finding.id == request.finding_id), None)
    if request.finding_id and not selected:
        reject("finding_not_found", "Finding not found.", 404)
    with Session(engine) as db:
        ensure_capacity(db, analysis_id)
        if request.regenerate_from:
            previous = load_report(db, analysis_id, request.regenerate_from)
            if (previous.finding_id, previous.draft_id, previous.draft_version) != (
                request.finding_id, request.draft_id, request.draft_version
            ):
                reject("investigation_scope", "Use the same finding scope when regenerating a report.")
    enforce_limits(engine, 60, "investigation_run", [(str(owner), user_limit), ("service", 30)])
    before, after = get_pair(engine, owner, details.before.id, details.after.id)
    context = build_context(report, compare_schemas(before, after), before, after, store, registry, selected, request.reason)
    if request.draft_id is not None:
        from ..migration.service import add_investigation_context

        add_investigation_context(engine, owner, analysis_id, request.draft_id,
                                  request.draft_version, request.migration_focus, context)
    return context


def assemble(generated, context, request, analysis_id, model, consented_at):
    validate_grounding(generated, context)
    local = {item.id: item for item in context.local}
    confirmed = dict.fromkeys([*generated.confirmed_findings, *(id_ for id_ in local if id_.startswith(("F", "C")))])
    return InvestigationReport(
        id=uuid4(), analysis_id=analysis_id, finding_id=request.finding_id, created_at=consented_at, model=model,
        consent_version=request.consent_version, regenerate_from=request.regenerate_from, reason=request.reason,
        draft_id=request.draft_id, draft_version=request.draft_version, migration_focus=request.migration_focus,
        summary=generated.summary, confirmed_findings=[local[id_] for id_ in confirmed],
        potential_impacts=generated.potential_impacts, supporting_evidence=context.local,
        recommendations=generated.recommendations, migration_considerations=generated.migration_considerations,
        validation_steps=generated.validation_steps, validation_queries=validation_queries(context),
        missing_information=list(dict.fromkeys([*context.missing, *generated.missing_information])),
        retrieved_sources=context.citations,
        limitations=[
            "This AI-generated interpretation does not change deterministic findings or experimental ML output.",
            "Check the evidence and test proposed steps independently. No migration or validation SQL was executed.",
            *generated.limitations,
        ],
    )


def save(engine, owner, report):
    if len(report.model_dump_json().encode()) > MAX_REPORT:
        reject("investigation_report_limit", "The investigation report is too large to save.", 413)
    with Session(engine) as db, db.begin():
        authorize(db, owner, report.analysis_id)
        locked = db.scalar(select(RiskAnalysis.id).where(RiskAnalysis.id == report.analysis_id).with_for_update())
        if locked is None:
            reject("analysis_not_found", "Analysis not found.", 404)
        ensure_capacity(db, report.analysis_id)
        db.add(Investigation(id=report.id, analysis_id=report.analysis_id, finding_id=report.finding_id,
                             created_at=report.created_at, model=report.model, report=report.model_dump(mode="json")))


def save_failure(engine, owner, analysis_id, payload, model, consented_at):
    with Session(engine) as db, db.begin():
        authorize(db, owner, analysis_id)
        locked = db.scalar(select(RiskAnalysis.id).where(RiskAnalysis.id == analysis_id).with_for_update())
        if locked is None:
            return
        older = (select(Investigation.id)
                 .where(Investigation.analysis_id == analysis_id, FAILURE_STATUS == "failed")
                 .order_by(Investigation.created_at.desc(), Investigation.id).offset(MAX_SAVED - 1))
        db.execute(delete(Investigation).where(Investigation.id.in_(older)))
        db.add(Investigation(id=uuid4(), analysis_id=analysis_id, finding_id=payload.finding_id,
                             model=model, created_at=consented_at, report={
                                 "status": "failed", "draft_id": str(payload.draft_id) if payload.draft_id else None,
                                 "draft_version": payload.draft_version,
                             }))
