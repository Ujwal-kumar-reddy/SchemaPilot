from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.rate_limit import enforce_limits
from ..ingestion.validation import reject
from ..intelligence.compare import compare_schemas
from ..intelligence.snapshots import get_pair
from ..models import MigrationDraft, MigrationVersion, RiskAnalysis
from ..risk.analyses import load_analysis, rows_for
from .planner import generate, seed
from .sandbox import sandbox_validation
from .schema import DraftDetail, DraftSummary, DraftVersion, SandboxReport, ValidationReport
from .sql import MAX_BYTES, Unsupported, compile_sql
from .validation import DESTRUCTIVE, digest, generate_checks, validate

MAX_VERSIONS = 30
MAX_DRAFTS = 12
MAX_EVENTS = 240
REVIEW_ACTIONS = {
    "created", "version_saved", "static_passed", "static_failed", "review_under_review", "review_approved",
    "review_rejected", "export_forward", "export_rollback",
}


def scoped_analysis(owner):
    return rows_for(owner).with_only_columns(RiskAnalysis.id)


def owned(db, owner, draft_id, *, lock=False):
    query = select(MigrationDraft).where(MigrationDraft.id == draft_id,
                                         MigrationDraft.analysis_id.in_(scoped_analysis(owner)))
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        reject("draft_not_found", "Migration draft not found.", 404)
    return row


def get_version(db, draft, number):
    row = db.get(MigrationVersion, (draft.id, number))
    if row is None:
        reject("version_not_found", "Migration version not found.", 404)
    return row


def require_current(draft, version):
    if draft.current_version != version:
        reject("draft_version_conflict", "The current draft version changed. Reload before continuing.", 409)


def record(draft, action, version, status=None):
    if len(draft.events) >= MAX_EVENTS:
        reject("draft_audit_limit", "The migration audit history limit was reached. Create a new draft.", 409)
    if status is not None:
        draft.status = status
    draft.events = [*draft.events, {
        "action": action, "version": version, "status": draft.status, "created_at": datetime.now(UTC).isoformat(),
    }]


def snapshot_context(engine, owner, analysis_id):
    analysis, report = load_analysis(engine, owner, analysis_id)
    before, target = get_pair(engine, owner, analysis.before.id, analysis.after.id)
    return before, target, report


def make_draft(engine, owner, analysis_id):
    before, target, _ = snapshot_context(engine, owner, analysis_id)
    changes = compare_schemas(before, target)
    provenance = {
        "baseline_sql": None, "target_sql": None, "generated_sql": "", "generated_rollback": None,
        "generation_notes": [], "rollback_limitations": [],
    }
    for key, snapshot in (("baseline_sql", before), ("target_sql", target)):
        try:
            provenance[key] = seed(snapshot).sql
        except Unsupported as error:
            provenance["generation_notes"].append(str(error))
    if not provenance["generation_notes"]:
        try:
            provenance["generated_sql"] = generate(before, target, changes).sql
            if not provenance["generated_sql"] and changes:
                provenance["generation_notes"].append("No supported SQL was generated for the modeled changes.")
        except Unsupported as error:
            provenance["generation_notes"].append(str(error))
        try:
            provenance["generated_rollback"] = generate(target, before).sql or None
        except Unsupported as error:
            provenance["rollback_limitations"].append(str(error))
    if (any(item.change == "removed" and item.object_type in {"table", "column"} for item in changes)
            or any(item.kind in DESTRUCTIVE for item in compile_sql(provenance["generated_sql"]))):
        provenance["rollback_limitations"].append(
            "Recreated structures cannot restore deleted or converted values. Preserve verified backups and review a data recovery plan."
        )
    if provenance["generated_rollback"] is not None:
        provenance["rollback_limitations"].append("Generated rollback SQL restores modeled structure only and requires human review.")
        if any(item.kind in DESTRUCTIVE for item in compile_sql(provenance["generated_rollback"])):
            provenance["rollback_limitations"].append("The rollback can discard or change data written after the migration.")
    status = "generated" if provenance["generated_sql"] else "draft"
    with Session(engine) as db, db.begin():
        lock = db.scalar(select(RiskAnalysis.id).where(RiskAnalysis.id == analysis_id).with_for_update())
        if lock is None or db.scalar(scoped_analysis(owner).where(RiskAnalysis.id == analysis_id)) is None:
            reject("analysis_not_found", "Assessment not found.", 404)
        count = db.scalar(select(func.count()).select_from(MigrationDraft).where(MigrationDraft.analysis_id == analysis_id))
        if count >= MAX_DRAFTS:
            reject("draft_quota", "This assessment has reached its draft limit.", 409)
        row = MigrationDraft(analysis_id=analysis_id, status=status, current_version=1, plan=provenance, events=[])
        record(row, "created", 1)
        db.add(row)
        db.flush()
        db.add(MigrationVersion(draft_id=row.id, version=1, sql=provenance["generated_sql"]))
        return row.id


def summary(row):
    return DraftSummary(id=row.id, analysis_id=row.analysis_id, status=row.status,
                        current_version=row.current_version, created_at=row.created_at)


def draft_list(engine, owner, analysis_id):
    with Session(engine) as db:
        if db.scalar(scoped_analysis(owner).where(RiskAnalysis.id == analysis_id)) is None:
            reject("analysis_not_found", "Assessment not found.", 404)
        rows = db.scalars(select(MigrationDraft).where(MigrationDraft.analysis_id == analysis_id)
                          .order_by(MigrationDraft.created_at.desc()).limit(MAX_DRAFTS))
        return [summary(row) for row in rows]


def details(engine, owner, draft_id, version, sandbox):
    with Session(engine) as db:
        row = owned(db, owner, draft_id)
        entry = get_version(db, row, version if version is not None else row.current_version)
        data = summary(row).model_dump()
        plan, events = row.plan, row.events
        numbers = list(db.scalars(select(MigrationVersion.version).where(MigrationVersion.draft_id == draft_id)
                                  .order_by(MigrationVersion.version.desc())))
        version_status = row.status if entry.version == row.current_version else next((
            event["status"] for event in reversed(events)
            if event["version"] == entry.version and event["action"] in REVIEW_ACTIONS
        ), "draft")
        version_data = DraftVersion(version=entry.version, status=version_status, sql=entry.sql, reviewed_rollback=entry.reviewed_rollback,
                                    created_at=entry.created_at, review_digest=digest(entry.sql, entry.reviewed_rollback),
                                    validation=entry.validation, sandbox=entry.sandbox)
    before, target, report = snapshot_context(engine, owner, data["analysis_id"])
    return DraftDetail(**data, **plan, events=events, versions=numbers, version=version_data,
                       changes=compare_schemas(before, target)[:80], risks=report.findings[:40], sandbox_available=sandbox is not None)


def edit(engine, owner, draft_id, payload):
    if (len(payload.sql.encode()) > MAX_BYTES
            or len((payload.reviewed_rollback or "").encode()) > MAX_BYTES):
        reject("draft_size", "Each SQL direction must fit within 64 KiB.", 413)
    if bool(payload.reviewed_rollback and payload.reviewed_rollback.strip()) != payload.rollback_reviewed:
        reject("rollback_review_required", "Explicitly review nonempty rollback SQL before saving it.")
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        require_current(draft, payload.current_version)
        if draft.current_version >= MAX_VERSIONS:
            reject("draft_version_limit", "This draft has reached its version limit.", 409)
        draft.current_version += 1
        record(draft, "version_saved", draft.current_version, "draft")
        db.add(MigrationVersion(draft_id=draft.id, version=draft.current_version, sql=payload.sql,
                                reviewed_rollback=payload.reviewed_rollback or None))
        return draft.current_version


def review(engine, owner, draft_id, payload):
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        require_current(draft, payload.version)
        if payload.status == "approved":
            entry = get_version(db, draft, payload.version)
            if draft.status != "validated" or not entry.validation or entry.validation["status"] != "passed":
                reject("draft_validation_required", "Pass deterministic validation before approving this exact version.", 409)
        elif payload.status == "under_review" and draft.status not in {"draft", "generated", "validated", "under_review"}:
            reject("draft_review_transition", "Save a new version to reopen this review.", 409)
        elif draft.status == "exported":
            reject("draft_review_transition", "Save a new version to change an exported review.", 409)
        record(draft, "review_" + payload.status, payload.version, payload.status)


def static_validate(engine, owner, draft_id, payload):
    with Session(engine) as db:
        draft = owned(db, owner, draft_id)
        require_current(draft, payload.version)
        if draft.status in {"approved", "rejected", "exported"}:
            reject("draft_review_transition", "Save a new version before revalidating a finalized review.", 409)
        row = get_version(db, draft, payload.version)
        sql, rollback, analysis_id = row.sql, row.reviewed_rollback, draft.analysis_id
    before, target, _ = snapshot_context(engine, owner, analysis_id)
    report = validate(before, target, sql, rollback)
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        require_current(draft, payload.version)
        if draft.status in {"approved", "rejected", "exported"}:
            reject("draft_review_transition", "The review was finalized while validation ran.", 409)
        row = get_version(db, draft, payload.version)
        row.validation = report.model_dump(mode="json")
        record(draft, "static_" + report.status, payload.version, "validated" if report.status == "passed" else "under_review")
        return report


def regenerate_rollback(engine, owner, draft_id, version):
    with Session(engine) as db:
        draft = owned(db, owner, draft_id)
        require_current(draft, version)
        analysis_id = draft.analysis_id
    before, target, _ = snapshot_context(engine, owner, analysis_id)
    result, reason = None, None
    try:
        result = generate(target, before).sql or None
    except Unsupported as error:
        reason = str(error)
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        require_current(draft, version)
        notes = draft.plan["rollback_limitations"]
        draft.plan = draft.plan | {
            "generated_rollback": result,
            "rollback_limitations": list(dict.fromkeys([*notes, *([reason] if reason else [])])),
        }
        record(draft, "rollback_suggested", version)


def run_sandbox(engine, owner, draft_id, payload, config):
    if not payload.approved:
        reject("sandbox_consent_required", "Explicit approval is required before sandbox execution.", 403)
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        require_current(draft, payload.version)
        if draft.status == "rejected":
            reject("draft_review_transition", "Save a new version before testing a rejected draft.", 409)
        row = get_version(db, draft, payload.version)
        validation = ValidationReport.model_validate(row.validation) if row.validation else None
        if (not validation or validation.status != "passed"
                or payload.review_digest != validation.review_digest
                or payload.review_digest != digest(row.sql, row.reviewed_rollback)):
            reject("sandbox_validation_required", "Validate and approve the exact current SQL version before sandbox execution.", 409)
        if payload.check_rollback and not row.reviewed_rollback:
            reject("sandbox_rollback_required", "Save a human-reviewed rollback before testing it.", 409)
        sql, rollback, analysis_id = row.sql, row.reviewed_rollback if payload.check_rollback else None, draft.analysis_id
        record(draft, "sandbox_approved_with_rollback" if payload.check_rollback else "sandbox_approved", payload.version)
    enforce_limits(engine, 60, "migration_sandbox", [(str(owner), 2), ("service", 5)])
    before, target, _ = snapshot_context(engine, owner, analysis_id)
    result = sandbox_validation(config, before, target, sql, rollback, validation.tests)
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        row = get_version(db, draft, payload.version)
        row.sandbox = result.model_dump(mode="json")
        record(draft, "sandbox_" + result.status, payload.version)
    return result


def test_results(engine, owner, draft_id, version):
    with Session(engine) as db:
        draft = owned(db, owner, draft_id)
        row = get_version(db, draft, version)
        if row.sandbox:
            return SandboxReport.model_validate(row.sandbox).tests
        if row.validation:
            return ValidationReport.model_validate(row.validation).tests
        analysis_id = draft.analysis_id
    before, target, _ = snapshot_context(engine, owner, analysis_id)
    return generate_checks(before, target)


def export(engine, owner, draft_id, version, direction):
    with Session(engine) as db, db.begin():
        draft = owned(db, owner, draft_id, lock=True)
        require_current(draft, version)
        if draft.status not in {"approved", "exported"}:
            reject("draft_approval_required", "Approve the current version before exporting migration files.", 409)
        row = get_version(db, draft, version)
        validation = ValidationReport.model_validate(row.validation) if row.validation else None
        if not validation or validation.status != "passed" or validation.review_digest != digest(row.sql, row.reviewed_rollback):
            reject("draft_validation_required", "Validate the exact version before exporting.", 409)
        contents = validation.compiled_rollback if direction == "rollback" else validation.compiled_sql
        if not contents:
            reject("draft_export_empty", "No reviewed SQL is available in this direction.", 409)
        record(draft, "export_" + direction, version, "exported")
        return contents


def add_investigation_context(engine, owner, analysis_id, draft_id, version, focus, context):
    from ..investigation.schema import LocalEvidence

    with Session(engine) as db:
        draft = owned(db, owner, draft_id)
        if draft.analysis_id != analysis_id:
            reject("draft_not_found", "Migration draft not found for this assessment.", 404)
        row = get_version(db, draft, version)
        try:
            statements = compile_sql(row.sql)
        except Unsupported:
            statements = []
            context.missing.append("Edited SQL could not be projected into the supported DDL subset.")
        operations = []
        for position, statement in enumerate(statements[:16], 20):
            ref = f"C{position}"
            operations.append({"ref": ref, "operation": statement.kind})
            context.local.append(LocalEvidence(id=ref, description=f"Saved draft operation: {statement.kind.replace('_', ' ')}.",
                                               object_name=statement.object_name))
        if len(statements) > len(operations):
            context.missing.append("Additional draft operations were omitted from the anonymized context.")
        context.outbound["migration_draft"] = {
            "focus": focus, "operations_in_order": operations, "has_reviewed_rollback": bool(row.reviewed_rollback),
            "static_status": ValidationReport.model_validate(row.validation).status if row.validation else "not_run",
            "sandbox_status": SandboxReport.model_validate(row.sandbox).status if row.sandbox else "not_run",
        }
