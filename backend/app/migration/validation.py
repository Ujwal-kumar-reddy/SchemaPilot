from hashlib import sha256
import json
from uuid import UUID

from ..intelligence.compare import compare_schemas
from ..intelligence.extract import InputFile, extract_schema
from ..intelligence.graph import build_graph
from .planner import seed
from .schema import Check, ValidationFinding, ValidationReport
from .sql import Unsupported, compile_sql

SOURCE_ID = UUID("00000000-0000-0000-0000-000000000008")
DESTRUCTIVE = {"drop_table", "drop_column", "alter_type"}
REPLAY_NOTICE = "DROP CONSTRAINT was recorded. Effects on foreign keys and implicit indexes are not replayed."


def issue(rule, severity, evidence, recommendation, statement=None, object_name=None):
    return ValidationFinding(rule_id=rule, severity=severity, evidence=evidence, recommendation=recommendation,
                             statement=statement, object_name=object_name)


def digest(sql, rollback):
    return sha256(json.dumps([sql, rollback], ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def generate_checks(before, after):
    checks = [Check(id="schema", kind="schema", object_name="public", expectation="Catalog matches the target snapshot.")]
    for item in compare_schemas(before, after):
        if item.object_type not in {"table", "column", "constraint", "index"} or len(checks) >= 50:
            continue
        requirement = "Object is absent." if item.change == "removed" else {
            "table": "Table exists in the expected schema.",
            "column": "Column exists with the expected type, nullability and default.",
            "constraint": "Constraint exists, matches the expected definition and is validated.",
            "index": "Index exists with the expected keys and uniqueness.",
        }[item.object_type]
        table = after.tables.get(item.table_id) or before.tables.get(item.table_id)
        shape = item.current or item.previous or {}
        member = shape.get("name") if item.object_type != "table" else None
        checks.append(Check(id=item.id, kind=item.object_type, object_name=item.name, expectation=requirement,
                            relation=table.name if table else None, member=member,
                            expected_present=item.change != "removed"))
    checks.append(Check(id="data", kind="compatibility", object_name="Existing rows and clients",
                        expectation="Representative data and older clients require separate compatibility tests."))
    return checks


def consistency(document):
    graph, _ = build_graph(document)
    findings = [issue("SCHEMA_DEPENDENCY", "error", entry.message, "Resolve the referenced object or key definition.")
                for entry in graph.issues]
    for table in document.tables.values():
        for constraint in table.constraints.values():
            label = f"{table.name}.{constraint.name or constraint.kind}"
            if any(name not in table.columns for name in constraint.columns):
                findings.append(issue("CONSTRAINT_COLUMNS", "error", "A constraint references a missing local column.",
                                      "Correct the constraint column list.", object_name=label))
            if constraint.kind != "foreign_key" or constraint.target_id not in document.tables:
                continue
            parent = document.tables[constraint.target_id]
            keys = constraint.target_columns or next((x.columns for x in parent.constraints.values() if x.kind == "primary_key"), [])
            unique = any(item.kind in {"unique", "primary_key"} and set(item.columns) == set(keys)
                         for item in parent.constraints.values()) or any(
                item.unique and item.predicate is None and not item.include and set(item.columns) == set(keys)
                for item in parent.indexes.values()
            )
            if len(keys) != len(constraint.columns) or not unique or any(name not in parent.columns for name in keys):
                findings.append(issue("FOREIGN_KEY_TARGET", "error", "The foreign key has missing columns or no matching unique key.",
                                      "Use an existing primary or unique key with the same arity.", object_name=label))
            elif all(name in table.columns for name in constraint.columns):
                pairs = [(table.columns[left].data_type, parent.columns[right].data_type)
                         for left, right in zip(constraint.columns, keys, strict=True)]
                if any(left != right for left, right in pairs):
                    findings.append(issue("FOREIGN_KEY_TYPES", "warning",
                                          "Referencing and referenced column types differ.",
                                          "Verify PostgreSQL coercion and existing rows in the target environment.", object_name=label))
    return findings


def replay(text):
    result = extract_schema([InputFile(SOURCE_ID, "virtual-migration.sql", "sql", text.encode())])
    # All statements have passed the closed grammar. Check dependencies and projected indexes
    # separately, so this structural extractor notice does not by itself block replay.
    result.diagnostics = [item for item in result.diagnostics if item.message != REPLAY_NOTICE]
    return result


def validate(before, target, sql, rollback=None):
    findings = []
    checks = generate_checks(before, target)
    review = digest(sql, rollback)
    try:
        operations = compile_sql(sql)
        syntax = "accepted_subset"
    except Unsupported as error:
        findings.append(issue("DDL_SUBSET", "error", str(error), "Correct the syntax or remove the unsupported operation.", error.statement))
        return ValidationReport(status="failed", syntax="rejected", statements=0, review_digest=review,
                                findings=findings, tests=checks)
    for operation in operations:
        if operation.kind in DESTRUCTIVE:
            findings.append(issue("POTENTIAL_DATA_LOSS", "warning", "This operation can remove or transform stored values.",
                                  "Review backups, data profiling and consumer compatibility before deployment.",
                                  operation.sql, operation.object_name))
        if (operation.kind == "drop_constraint" or operation.sql.endswith((" SET NOT NULL", " DROP DEFAULT"))
                or operation.kind == "add_column" and operation.sql.endswith(" NOT NULL") and " DEFAULT " not in operation.sql):
            findings.append(issue("COMPATIBILITY_REVIEW", "warning",
                                  "Existing rows, old writers, or consumers may depend on the original behavior.",
                                  "Verify representative data and supported application versions.",
                                  operation.sql, operation.object_name))
    compiled = ";\n".join(item.sql for item in operations) + (";\n" if operations else "")
    reverse = None
    try:
        statements = seed(before).sql + compiled
        applied = replay(statements)
        for diagnostic in applied.diagnostics[:20]:
            if diagnostic.level != "info":
                findings.append(issue("STATIC_DDL", "error", diagnostic.message, "Correct the referenced object or operation."))
        findings.extend(consistency(applied))
        findings.extend(consistency(target))
        if seed(applied).sql != seed(target).sql:
            findings.append(issue("TARGET_MISMATCH", "error", "Static replay did not produce the same modeled definitions and column order.",
                                  "Compare the migration operations with the destination snapshot."))
        if rollback is not None:
            rollback_plan = compile_sql(rollback)
            reverse = ";\n".join(item.sql for item in rollback_plan) + (";\n" if rollback_plan else "")
            reversed_sql = seed(target).sql + reverse
            restored = replay(reversed_sql)
            if any(item.level != "info" for item in restored.diagnostics) or seed(restored).sql != seed(before).sql:
                findings.append(issue("ROLLBACK_MISMATCH", "error", "Reviewed rollback does not recreate the baseline structure.",
                                      "Correct the rollback script or remove it from this version."))
    except Unsupported as error:
        findings.append(issue("UNMODELED_SCHEMA", "error", str(error), "Resolve unsupported definitions before validation.", error.statement))
    return ValidationReport(status="failed" if any(item.severity == "error" for item in findings) else "passed",
                            syntax=syntax, statements=len(operations), review_digest=review,
                            compiled_sql=compiled, compiled_rollback=reverse, findings=findings[:150], tests=checks)
