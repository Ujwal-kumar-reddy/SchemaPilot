from dataclasses import dataclass
import re

from ..intelligence.schema import Constraint, Index, identifier

from .changes import Change, loss_reason, rewrite_evidence, text_widened
from .dependencies import Dependencies, Impact, covers_columns, covers_fk, object_ref, simple_terms, target_columns
from .schema import Category, Evidence, RiskFinding, Severity, Subject

EVIDENCE_LIMIT = 24


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    category: Category
    severity: Severity
    trigger: str
    required_evidence: str
    description: str
    mitigation: str
    certainty: str = "conditional"


DROP_TABLE = Rule("DROP_TABLE", "Table removed", "destructive", "critical", "Table absent after comparison",
                  "A table in the before snapshot and no matching table identity after",
                  "The table definition disappears. Dropping the table would remove its stored rows and can break older consumers.",
                  "Verify the removal is intentional. Preserve required data and retire dependent reads and writes first.", "observed")
DROP_COLUMN = Rule("DROP_COLUMN", "Column removed", "destructive", "high", "Column absent on a retained table",
                   "A column in the before snapshot and no matching column identity after",
                   "The column definition disappears. Dropping it would remove stored values and may break older readers or writers.",
                   "Deploy application compatibility changes first. Archive required values and remove the column in a later release.", "observed")
DROP_CONSTRAINT = Rule("DROP_CONSTRAINT", "Constraint removed", "destructive", "medium", "Named or structural check disappears",
                       "A removed check constraint on a retained table",
                       "A recorded check is removed, so future rows could fall outside the former invariant.",
                       "Confirm where the invariant will be enforced and test representative writes.", "observed")
DROP_FK = Rule("DROP_FOREIGN_KEY", "Foreign key removed", "integrity", "high", "Foreign key disappears on a retained table",
               "A before foreign-key definition with no matching after definition",
               "Removing the foreign key removes database enforcement of the recorded relationship.",
               "Verify dependent rows and write paths. Preserve referential enforcement if the relationship still applies.", "observed")
DROP_INDEX = Rule("DROP_INDEX", "Index removed", "performance", "medium", "An explicit index disappears on a retained table",
                  "A before index definition absent by identity after",
                  "An index is removed. Queries that relied on it may lose an access path.",
                  "Compare representative query plans and check replacement coverage before removing the index.")
TYPE = Rule("COLUMN_TYPE_CHANGED", "Column type changed", "compatibility", "medium", "Two known canonical types differ",
            "Before and after declared types for the same column",
            "The column's declared type changed. Cast behavior and older clients' type expectations may change.",
            "Check application serialization and validate the intended conversion with representative data.")
LOSSY = Rule("LOSSY_TYPE_CONVERSION", "Potentially lossy conversion", "compatibility", "high", "Recognized range, length, precision, or timestamp loss",
             "Both declared types and a supported narrowing predicate",
             "The known type change can discard information or reject existing values.",
             "Profile the source range, length, or precision and validate a reversible conversion with real data.")
TYPE_UNKNOWN = Rule("COLUMN_TYPE_UNRESOLVED", "Column type unresolved", "compatibility", "informational",
                    "Exactly one declared type is missing for a modified column", "A known and an unresolved declaration for the same column",
                    "Extraction does not establish whether the column type changed.",
                    "Resolve the missing declaration and rerun the analysis before relying on type compatibility.")
NOT_NULL = Rule("TIGHTEN_NULLABILITY", "Nullable column becomes required", "compatibility", "high", "Explicit true to false nullability",
                "Before nullable=true and after nullable=false on a retained column",
                "Existing NULL rows or older writers can violate the requirement. PostgreSQL may need to validate existing rows.",
                "Check existing NULLs and older writers. Plan a backfill and validate before enforcing the requirement.")
DEFAULT = Rule("REMOVE_DEFAULT", "Default removed", "backward_compatibility", "medium", "Recorded default removed without generated replacement",
               "A before default expression and no after default or generated value",
               "Older writers that omit the column may insert NULL or fail when the column is required.",
               "Confirm all supported writers supply a value or retain a compatible default during rollout.")
REQUIRED = Rule("ADD_REQUIRED_COLUMN", "Required column added without a default", "backward_compatibility", "high",
                "New required column without a default or generated value on a retained table",
                "Explicit false nullability and absence of default and generation on a column added to a retained table",
                "Existing rows or older writers can lack a value for the new column.",
                "Stage the column addition and validate the backfill and every supported writer before making it required.")
PK = Rule("PRIMARY_KEY_CHANGED", "Primary key changed", "integrity", "high", "Primary-key definition added, removed, or altered on a retained table",
          "A changed primary-key definition in the structural comparison",
          "The declared row identity changes. Foreign keys, uniqueness assumptions, or application identity mappings may be affected.",
          "Review referencing keys, duplicate values, nulls, and all readers that rely on the old row identity.")
UNIQUE = Rule("UNIQUE_CONSTRAINT_CHANGED", "Unique constraint changed", "integrity", "medium", "Unique definition added, removed, or altered",
              "A changed unique constraint on a retained table",
              "Declared uniqueness changes. Existing duplicates can block a new restriction, and removal can permit new duplicates.",
              "Check duplicate values and callers that rely on the former uniqueness guarantee.")
FK = Rule("FOREIGN_KEY_CHANGED", "Foreign key added or modified", "integrity", "high", "A retained table gains or changes a foreign key",
          "An added or modified foreign-key definition",
          "The referenced key or referential enforcement changes. Existing data and older write paths can violate the new declaration.",
          "Validate orphan rows and review delete and update actions before enabling the new constraint.")
REFERENCED = Rule("REFERENCED_COLUMN_CHANGED", "Referenced column changed", "integrity", "high", "An exact before FK reference matches a changed column",
                  "A removed or known type-changed column and an observed inbound FK with matching target column",
                  "A recorded foreign key references this column. Removing it or changing its type may require coordinated changes.",
                  "Compare both ends of the foreign key and plan a coordinated migration for the referenced and referencing columns.")
BROKEN = Rule("NEW_DEPENDENCY_VIOLATION", "New potential dependency violation", "integrity", "high", "A surviving or new FK has a newly inconsistent endpoint",
              "An after FK and comparison evidence for an affected local column, previously known target, or referenced key",
              "A foreign-key declaration conflicts with the available after definitions.",
              "Restore the missing declaration or revise the FK. Verify complete schema coverage before applying changes.")
SCAN = Rule("CONSTRAINT_VALIDATION_COST", "Constraint validation may be expensive", "performance", "medium",
            "An existing table gains or changes a supported enforcing constraint",
            "An added or modified FK, check, unique, or primary-key definition on an already present table",
            "Validation or backing-index creation may scan existing rows or consume operational capacity.",
            "Measure table size, lock tolerance, and validation cost in a production-like environment.")
REWRITE = Rule("POSSIBLE_TABLE_REWRITE", "Possible table rewrite", "performance", "medium", "Known physical conversion or stored value generation",
               "A supported non-binary type transition or a newly added identity, stored generated, or recognized volatile default column",
               "The observed change can rewrite an existing PostgreSQL table and its indexes, depending on the applied DDL.",
               "Check the actual DDL and PostgreSQL version. Estimate rewrite, locking, and free-space requirements before rollout.")
MISSING_INDEX = Rule("FK_WITHOUT_OBSERVED_INDEX", "No covering foreign-key index observed", "performance", "low",
                     "A new or changed FK lacks full simple leading-key coverage, or previously observed coverage disappears",
                     "After FK local columns with comparison evidence for a changed FK or changed supporting coverage",
                     "The after snapshot shows no full simple index on the referencing columns. Parent-side actions may scan referencing rows.",
                     "Check the full index inventory and measure representative parent updates or deletes before adding an index.")
DOWNSTREAM = Rule("DOWNSTREAM_DEPENDENCY_IMPACT", "Downstream foreign-key dependencies", "backward_compatibility", "medium",
                  "A destructive or compatibility change has an observed inbound dependency path",
                  "An affected table, column, or key and a relevant before foreign-key path",
                  "Recorded foreign-key paths connect this change to other tables. Downstream effects depend on the actual rollout.",
                  "Review the dependency paths and stage changes across the linked tables.")
ORM = Rule("ORM_RELATIONSHIP_IMPACT", "Statically declared ORM relationship affected", "backward_compatibility", "medium",
           "A retained model has a recorded ORM relationship to a table removed in the after snapshot",
           "A removed table and a resolved before ORM relationship from a surviving table",
           "An observed ORM declaration still has a model-side dependency on the removed table.",
           "Update or retire the mapped relationship and test older application versions before removing its table.")
ORM_CHANGED = Rule("ORM_MAPPING_CHANGED", "Static ORM mapping changed", "backward_compatibility", "low",
                   "A resolved ORM relationship on a retained table changes or disappears",
                   "A before ORM relationship with a resolved model target and a changed declaration",
                   "The statically resolved mapping changed. Older model code can still rely on the previous association.",
                   "Compare the old and new model mappings and exercise dependent reads and writes.")


def subject_for(change: Change, deps: Dependencies) -> Subject:
    side = "after" if change.after else "before"
    table = deps.docs[side].tables[change.table_id]
    definition = change.after or change.before
    label = definition.get("name") or definition.get("kind", change.kind).replace("_", " ")
    name = object_ref(table, "table", table, side).name
    return Subject(kind=change.kind, id=definition["id"], name=name if change.kind == "table" else f"{name}.{label}",
                   table_id=table.id, side=side)


def emit(rule: Rule, subject: Subject, changes: list[Change], impact: Impact = Impact(), *,
         detail: str | None = None, severity: Severity | None = None, before=None, after=None, source=None) -> RiskFinding:
    comparisons = sorted({finding.id for change in changes for finding in change.findings})
    sources = {(ref.file_id, ref.line, ref.statement): ref
               for ref in [*(origin for change in changes for origin in change.sources),
                           *(origin for path in impact.paths[:EVIDENCE_LIMIT] for origin in path.sources),
                           *([source] if source else [])]}
    first = changes[0]
    return RiskFinding(
        id=identifier(rule.id, subject.id, *comparisons), rule_id=rule.id, rule_name=rule.name,
        category=rule.category, severity=severity or rule.severity, certainty=rule.certainty,
        description=detail or rule.description, mitigation=rule.mitigation,
        trigger=rule.trigger, required_evidence=rule.required_evidence, subject=subject,
        evidence=Evidence(
            comparison_ids=comparisons, before=first.before if before is None else before,
            after=first.after if after is None else after, sources=list(sources.values()),
            paths=list(impact.paths[:EVIDENCE_LIMIT]), paths_omitted=max(0, len(impact.paths) - EVIDENCE_LIMIT),
            related=list(impact.objects[:EVIDENCE_LIMIT]), related_omitted=max(0, len(impact.objects) - EVIDENCE_LIMIT),
        ),
    )


def structural_rules(change: Change, deps: Dependencies, impact: Impact):
    subject = subject_for(change, deps)
    operation = change.operation
    old, new = change.types
    selected = []
    if operation == "removed":
        removed = {"table": DROP_TABLE, "column": DROP_COLUMN, "index": DROP_INDEX}
        if change.kind in removed:
            selected.append(removed[change.kind])
        if change.constraint == "check":
            selected.append(DROP_CONSTRAINT)
        if change.constraint == "foreign_key":
            selected.append(DROP_FK)
    if change.constraint in {"primary_key", "unique"}:
        selected.append(PK if change.constraint == "primary_key" else UNIQUE)
    if change.constraint == "foreign_key" and operation != "removed":
        selected.append(FK)
    if change.constraint in {"foreign_key", "check", "unique", "primary_key"} and operation != "removed":
        before = change.before or {}
        after = change.after or {}
        semantic_fields = ("kind", "columns", "target_id", "target_columns", "expression", "options")
        if any(before.get(key) != after.get(key) for key in semantic_fields):
            selected.append(SCAN)
    if change.tightened:
        selected.append(NOT_NULL)
    if change.removed_default:
        selected.append(DEFAULT)
    if change.required_addition:
        selected.append(REQUIRED)
    if change.kind == "relationship" and change.before and change.before.get("target_id"):
        selected.append(ORM_CHANGED)
    if change.type_changed:
        widened = text_widened(old, new)
        yield emit(TYPE, subject, [change], impact, severity="informational" if widened else None,
                   detail="The known text declaration widens without reducing its length limit. Review application type expectations." if widened else None)
        narrowing = loss_reason(old, new)
        if narrowing:
            yield emit(LOSSY, subject, [change], impact, detail=narrowing)
        if rewrite_evidence(old, new):
            selected.append(REWRITE)
    elif change.kind == "column" and operation == "modified" and (old is None) != (new is None):
        selected.append(TYPE_UNKNOWN)
    if change.kind == "column" and operation == "added":
        generated = (change.after.get("generated") or "").upper()
        default = (change.after.get("default") or "").strip()
        if ("IDENTITY" in generated or generated.endswith(" STORED")
                or re.match(r"(?i)^(?:clock_timestamp|random|nextval|gen_random_uuid)\s*\(", default)):
            selected.append(REWRITE)
    paths = tuple(path for path in impact.paths if path.kind == "foreign_key")
    if change.kind == "column" and paths and (operation == "removed" or change.type_changed):
        selected.append(REFERENCED)
    if paths and (change.kind in {"column", "table"} or change.constraint in {"primary_key", "unique"}) and any(
        path.tables[0].id != change.table_id for path in paths
    ):
        yield emit(DOWNSTREAM, subject, [change], Impact(paths, impact.objects))
    orm = tuple(path for path in impact.paths if path.kind == "orm" and path.tables[0].id in deps.docs["after"].tables
                and path.tables[0].id != change.table_id)
    if change.kind == "table" and operation == "removed" and orm:
        yield emit(ORM, subject, [change], Impact(orm))
    for rule in selected:
        yield emit(rule, subject, [change], impact)


def available_unique_key(table, columns):
    wanted = set(columns)
    return any(key.kind in {"unique", "primary_key"} and len(key.columns) == len(columns) and set(key.columns) == wanted
               for key in table.constraints.values()) or any(
        index.unique and index.predicate is None and not index.options and len(index.terms) == len(columns)
        and set(simple_terms(index)) == wanted for index in table.indexes.values()
    )


def violation(doc, child, key):
    if any(column not in child.columns for column in key.columns):
        return "An after foreign key refers to a local column absent from its table definition."
    parent = doc.tables.get(key.target_id or "")
    if not parent:
        return "The after foreign key references a table absent from the snapshot."
    columns = target_columns(parent, key)
    if len(columns) != len(key.columns) or any(column not in parent.columns for column in columns):
        return "The after foreign key has missing referenced columns or incompatible key arity."
    if not available_unique_key(parent, columns):
        return "The after snapshot shows no matching unique key for the referenced columns."
    return None


def dependency_rules(changes: list[Change], deps: Dependencies, coverage_complete: bool):
    before, after = deps.docs["before"], deps.docs["after"]
    per_table = {}
    for change in changes:
        per_table.setdefault(change.table_id, []).append(change)
    for child in after.tables.values():
        old_child = before.tables.get(child.id)
        for key in child.constraints.values():
            if key.kind != "foreign_key":
                continue
            key_id = key.id
            candidates = per_table.get(child.id, [])
            fk_change = next((item for item in candidates if item.constraint == "foreign_key"
                              and item.after and item.after["id"] == key_id), None)
            old_key = old_child.constraints.get(key_id) if old_child else None
            if fk_change and fk_change.before and old_child:
                old_key = old_child.constraints.get(fk_change.before["id"], old_key)
            parent_changes = per_table.get(key.target_id, [])
            parent = after.tables.get(key.target_id) or before.tables.get(key.target_id)
            target = set(target_columns(parent, key))
            relation_causes = ([fk_change] if fk_change else []) + [item for item in parent_changes if (
                item.kind == "table" and item.operation == "removed"
                or item.kind == "column" and item.operation == "removed"
                and item.before["name"] in target
                or item.constraint in {"primary_key", "unique"} and item.operation in {"removed", "modified"}
                and (set(item.before.get("columns", [])) == target or not target and item.constraint == "primary_key")
                or item.kind == "index" and item.before and item.before.get("unique")
                and set(item.before.get("columns", [])) == target and item.operation in {"removed", "modified"}
            )] + [item for item in candidates if (
                item.kind == "column" and item.operation == "removed" and item.before["name"] in key.columns
                or item.kind == "table" and item.operation == "added"
            )]
            subject = object_ref(child, "constraint", key, "after")
            known_parent = key.target_id in before.tables or key.target_id in after.tables
            issue = violation(after, child, key) if known_parent or any(name not in child.columns for name in key.columns) else None
            old_issue = violation(before, old_child, old_key) if old_child and old_key else None
            if issue and not old_issue and relation_causes:
                related = (object_ref(parent, "table", parent, "after" if parent.id in after.tables else "before"),) if parent else ()
                impact = deps.impact(fk_change) if fk_change else Impact(objects=related)
                yield emit(
                    BROKEN, subject, relation_causes, impact, detail=issue,
                    severity="high" if coverage_complete else "medium",
                    before={"foreign_key": old_key.model_dump(mode="json", exclude={"source"}) if old_key else None},
                    after={"foreign_key": key.model_dump(mode="json", exclude={"source"})}, source=key.source,
                )
            if old_child is None or not coverage_complete:
                continue
            old_covered = old_key is not None and covers_fk(old_child, old_key.columns)
            missing = not covers_fk(child, key.columns)
            causes = [fk_change] if fk_change and (old_key is None or old_key.columns != key.columns) else []
            if old_covered and missing:
                columns = old_key.columns
                for item in candidates:
                    if not item.before or not (item.kind == "index" or item.constraint in {"primary_key", "unique"}):
                        continue
                    model = Index if item.kind == "index" else Constraint
                    old = model.model_validate({**item.before, "source": item.sources[0]})
                    new = model.model_validate({**item.after, "source": item.sources[-1]}) if item.after else None
                    if covers_columns(old, columns) and (new is None or not covers_columns(new, columns)):
                        causes.append(item)
            if missing and causes:
                yield emit(
                    MISSING_INDEX, subject, causes, deps.impact(fk_change) if fk_change else Impact(), source=key.source,
                    before={"covering_index_observed": old_covered if old_key else None},
                    after={"covering_index_observed": False, "referencing_columns": key.columns},
                )
