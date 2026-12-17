import logging
import re
from dataclasses import dataclass

from ..ml.service import ModelUnavailable
from .groq import ProviderFailure
from .schema import Citation, GeneratedInvestigation, LocalEvidence, ValidationQuery

TOPICS = {
    "DROP_TABLE": "dropping tables data loss stored data retention dependent objects rolling clients",
    "DROP_COLUMN": "dropping column stored data loss removal dependent objects client compatibility",
    "DROP_CONSTRAINT": "removing constraints foreign key dependent constraints",
    "DROP_FOREIGN_KEY": "foreign key referencing constraints orphaned rows",
    "DROP_INDEX": "index removal concurrent build replacement query paths",
    "COLUMN_TYPE_CHANGED": "alter column type conversion cast rewrite",
    "LOSSY_TYPE_CONVERSION": "altering column data type conversion casts rewrite stored data",
    "COLUMN_TYPE_UNRESOLVED": "altering column data type conversion",
    "TIGHTEN_NULLABILITY": "alter table set not null nullability constraint validation existing rows",
    "REMOVE_DEFAULT": "alter column server defaults application compatibility old writers",
    "ADD_REQUIRED_COLUMN": "not null adding column nullability existing rows validation",
    "PRIMARY_KEY_CHANGED": "primary key constraint eligible referenced key dependency",
    "UNIQUE_CONSTRAINT_CHANGED": "unique constraint enforcement referenced key dependency",
    "FOREIGN_KEY_CHANGED": "foreign key referenced key referencing columns orphaned rows",
    "REFERENCED_COLUMN_CHANGED": "foreign key referencing column dependent objects",
    "NEW_DEPENDENCY_VIOLATION": "foreign key referenced key integrity referencing rows",
    "CONSTRAINT_VALIDATION_COST": "constraint validation existing rows alter table locking",
    "POSSIBLE_TABLE_REWRITE": "alter table column type conversion rewrite locking existing rows",
    "FK_WITHOUT_OBSERVED_INDEX": "foreign key referencing columns index query paths",
    "DOWNSTREAM_DEPENDENCY_IMPACT": "dependent objects foreign key compatibility rolling release",
    "ORM_RELATIONSHIP_IMPACT": "SQLAlchemy ORM mapping foreign key rolling compatibility",
    "ORM_MAPPING_CHANGED": "SQLAlchemy ORM mapping foreign key constraint",
}
CHANGE_TOPICS = {
    "column": "alter column nullability data type defaults",
    "table": "alter table removing tables dependent objects",
    "constraint": "constraint validation existing rows foreign key",
    "index": "index table concurrent replacement query paths",
    "relationship": "SQLAlchemy ORM foreign key mapping",
}
BUILTIN_TYPES = {
    "BIGINT", "BOOLEAN", "CHAR", "DATE", "DECIMAL", "DOUBLE PRECISION", "INT", "INTEGER", "JSON", "JSONB",
    "NUMERIC", "REAL", "SMALLINT", "TEXT", "TIME", "TIMESTAMP", "TIMESTAMPTZ", "UUID", "VARCHAR",
}
TYPE_PATTERN = re.compile(r"([A-Z ]+)(?:\(\s*\d{1,5}(?:\s*,\s*\d{1,5})?\s*\))?")
LINK = re.compile(r"[a-z][a-z0-9+.-]*://|www\.|mailto:|javascript:|data:[^\s]|\x60{3}|"
                  r"\]\s*\(|\]\s*\[|\]\s*:\s*\S|<\s*/?\s*a\b", re.I)
IN_TEXT_REF = re.compile(r"\b[FCDS]\d+\b")
UNVERIFIED_CERTAINTY = re.compile(
    r"\b(?:will (?:(?:always|definitely) )?(?:fail|succeed|cause data loss)|cannot fail|"
    r"guaranteed (?:safe|success)|safe to deploy|"
    r"rollback is safe|no dependenc(?:y|ies))\b", re.I,
)
logger = logging.getLogger(__name__)


def type_family(raw):
    match = TYPE_PATTERN.fullmatch(raw.strip().upper()) if isinstance(raw, str) and len(raw) <= 60 else None
    if not match or match[1] not in BUILTIN_TYPES:
        return "unknown_or_custom"
    return match[1].lower()


def shape(definition):
    if definition is None:
        return None
    nullable = definition.get("nullable")
    return {
        "type_family": type_family(definition.get("data_type")),
        "nullable": nullable if type(nullable) is bool else None,
        "has_default": definition.get("default") is not None,
    }


def locations(sources):
    return list(dict.fromkeys(f"{source.path}:{source.line}" for source in sources))[:4]


@dataclass
class InvestigationContext:
    outbound: dict
    local: list[LocalEvidence]
    citations: list[Citation]
    missing: list[str]


def build_context(report, changes, before, after, store, registry, selected=None, reason=None):
    findings = [selected] if selected else report.findings[:9]
    local, remote_diff, remote_findings, remote_paths = [], [], [], []
    aliases = {}

    def alias(kind, key):
        return aliases.setdefault((kind, key), f"{kind}-{len(aliases) + 1}")

    related_changes = {id_ for finding in findings for id_ in finding.evidence.comparison_ids}
    relevant = [change for change in changes if not selected or change.id in related_changes]
    relevant.sort(key=lambda item: item.id not in related_changes)
    change_lookup = {}
    for idx, change in enumerate(relevant[:14], 1):
        ref = f"C{idx}"
        change_lookup[change.id] = ref
        remote_diff.append({
            "id": ref, "object": alias(change.object_type, change.id), "kind": change.object_type,
            "operation": change.change, "table": alias("table", change.table_id) if change.table_id else None,
            "before": shape(change.previous) if change.object_type == "column" else None,
            "after": shape(change.current) if change.object_type == "column" else None,
        })
        local.append(LocalEvidence(id=ref, description=f"Schema comparison recorded {change.change} {change.object_type}.",
                                   object_name=change.name, source_locations=locations(change.sources)))
    paths = set()
    for idx, finding in enumerate(findings, 1):
        ref = f"F{idx}"
        remote_findings.append({
            "id": ref, "rule": finding.rule_id if finding.rule_id in TOPICS else "OTHER_RULE",
            "severity": finding.severity, "certainty": finding.certainty, "object_kind": finding.subject.kind,
            "table": alias("table", finding.subject.table_id), "changes": [
                change_lookup[id_] for id_ in finding.evidence.comparison_ids if id_ in change_lookup
            ],
        })
        local.append(LocalEvidence(id=ref, description=finding.rule_name, severity=finding.severity,
                                   finding_id=finding.id, object_name=finding.subject.name,
                                   source_locations=locations(finding.evidence.sources)))
        for path in finding.evidence.paths:
            key = (path.kind, path.side, tuple(table.id for table in path.tables))
            if key in paths or len(remote_paths) >= 8:
                continue
            paths.add(key)
            path_ref = f"D{len(remote_paths) + 1}"
            remote_paths.append({"id": path_ref, "kind": path.kind, "snapshot": path.side,
                                 "tables_in_observed_order": [alias("table", table.id) for table in path.tables[:12]],
                                 "truncated": len(path.tables) > 12, "finding": ref})
            local.append(LocalEvidence(id=path_ref, description=f"Observed {path.kind} path in the {path.side} snapshot.",
                                       object_name=" → ".join(table.name for table in path.tables[:12]),
                                       source_locations=locations(path.sources)))

    if not remote_diff and not remote_findings:
        raise ProviderFailure("investigation_no_evidence", "The assessment has no structural changes or findings to investigate.", 422)
    queries = [TOPICS[finding.rule_id] for finding in findings if finding.rule_id in TOPICS]
    queries.extend(CHANGE_TOPICS[item.object_type] for item in relevant[:14] if item.object_type in CHANGE_TOPICS)
    citations = store.retrieve(list(dict.fromkeys(queries)))
    missing = ["Stored rows, runtime locks, deployment order, and application client compatibility were not verified."]
    if not remote_paths:
        missing.append("No observed dependency path is in scope. This does not establish that dependents are absent.")
    if not citations:
        missing.append("The public documentation index did not return relevant excerpts for this scope.")
    if len(relevant) > len(remote_diff) or (not selected and len(report.findings) > len(findings)):
        missing.append("The evidence budget omitted some changes or findings. Inspect the deterministic assessment for full evidence.")
    if len(remote_paths) >= 8 or any(finding.evidence.paths_omitted for finding in findings):
        missing.append("Dependency paths are limited to eight anonymized examples.")
    coverage = report.summary.coverage
    if (coverage.before_blocking_diagnostics + coverage.after_blocking_diagnostics
            + coverage.before_graph_issues + coverage.after_graph_issues):
        missing.append("Parser diagnostics or unresolved graph edges limit coverage.")
    try:
        prediction = registry.predict(report.features)
        ml = {"status": "experimental", "class": prediction.predicted_class, "score_kind": "uncalibrated_scenario_score",
              "scores": {label: round(prediction.scores[label], 4) for label in ("low", "medium", "high")}}
    except (ModelUnavailable, ValueError, RuntimeError):
        ml = None
        missing.append("Experimental ML output was unavailable for this investigation.")
    outbound = {
        "confirmed_schema_changes": remote_diff, "deterministic_risk_findings": remote_findings,
        "observed_dependency_paths": remote_paths, "experimental_ml": ml,
        "retrieved_documentation": documentation_evidence(citations),
        "missing_information": missing, "focus": reason or "initial_investigation",
        "migration_features": report.features.model_dump(),
        "schema_extraction": {"dialect": "postgresql", "before_tables": len(before.tables), "after_tables": len(after.tables),
                              "coverage": coverage.model_dump(exclude={"limitations"})},
    }
    return InvestigationContext(outbound, local, citations, missing)


def documentation_evidence(citations):
    return [item.model_dump(mode="json", exclude={"url", "relevance", "verified_on"}) for item in citations]


def grounding_failure(field, reason):
    return ProviderFailure("provider_ungrounded", "Groq returned unsupported claims, references, or links.", 502,
                           validation=(field, reason))


def validate_grounding(generated: GeneratedInvestigation, context: InvestigationContext):
    valid = {item.id for item in context.local} | {item.id for item in context.citations}
    confirmed = {item.id for item in context.local if item.id.startswith(("C", "F"))}
    if not set(generated.confirmed_findings) <= confirmed:
        raise grounding_failure("confirmed_findings", "unknown_confirmed_reference")
    if len(set(generated.confirmed_findings)) != len(generated.confirmed_findings):
        raise grounding_failure("confirmed_findings", "duplicate_confirmed_reference")
    sections = {"summary": [generated.summary], "potential_impacts": generated.potential_impacts,
                "recommendations": generated.recommendations, "migration_considerations": generated.migration_considerations,
                "validation_steps": generated.validation_steps}
    for field, items in sections.items():
        for index, item in enumerate(items):
            location = f"{field}[{index}]"
            if not set(item.evidence) <= valid:
                raise grounding_failure(location, "unknown_evidence_reference")
            if not any(ref[0] in "FCD" for ref in item.evidence):
                raise grounding_failure(location, "missing_local_evidence")
            validate_text(item.text, set(item.evidence), location)
    for field in ("missing_information", "limitations"):
        for index, text in enumerate(getattr(generated, field)):
            validate_text(text, valid, f"{field}[{index}]")


def validate_text(text, allowed, field):
    if not set(IN_TEXT_REF.findall(text)) <= allowed:
        raise grounding_failure(field, "unattached_inline_reference")
    if LINK.search(text):
        raise grounding_failure(field, "link_or_code_fence")
    if UNVERIFIED_CERTAINTY.search(text):
        raise grounding_failure(field, "unsupported_certainty")


async def generate_grounded(provider, context):
    confirmed = tuple(item.id for item in context.local if item.id.startswith(("F", "C")))
    evidence = tuple(dict.fromkeys([*(item.id for item in context.local), *(item.id for item in context.citations)]))
    correction = None
    for attempt in (1, 2):
        try:
            generated = await provider.generate(context.outbound, confirmed_refs=confirmed, evidence_refs=evidence,
                                                correction=correction)
            validate_grounding(generated, context)
            return generated
        except ProviderFailure as error:
            if error.code not in {"provider_invalid_output", "provider_ungrounded"}:
                raise
            field, reason = error.validation or ("completion", "invalid_provider_output")
            logger.warning("investigation_validation_failed attempt=%d field=%s reason=%s", attempt, field, reason)
            if attempt == 2:
                raise
            correction = f"{field}: {reason}. Use only allowed evidence, state uncertainty, and return valid JSON."


def validation_queries(context):
    rules = {entry["rule"] for entry in context.outbound["deterministic_risk_findings"]}
    queries = []
    if "TIGHTEN_NULLABILITY" in rules:
        queries.append(ValidationQuery(
            purpose="Count current NULL values with the target column in scope.",
            template="SELECT COUNT(*) FROM <qualified_table> WHERE <column> IS NULL",
        ))
    if rules & {"FOREIGN_KEY_CHANGED", "NEW_DEPENDENCY_VIOLATION"}:
        queries.append(ValidationQuery(
            purpose="Count non-null references without a matching parent. Adapt key and NULL predicates to the constraint.",
            template="SELECT COUNT(*) FROM <referencing_table> AS c WHERE <key_present_predicate> "
                     "AND NOT EXISTS (SELECT 1 FROM <referenced_table> AS p WHERE <key_match_predicate>)",
        ))
    return queries
