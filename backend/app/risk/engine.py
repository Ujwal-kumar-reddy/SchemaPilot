from collections import Counter

from ..intelligence.schema import SchemaDocument
from .changes import renamed_equivalents, structural_changes
from .dependencies import Dependencies, object_ref
from .features import features_from_changes
from .rules import dependency_rules, structural_rules, subject_for
from .schema import Assessment, Coverage, RiskSummary, SEVERITIES, SeverityCounts


def assess(before: SchemaDocument, after: SchemaDocument) -> Assessment:
    changes = structural_changes(before, after)
    dependencies = Dependencies(before, after)
    impacts = {item.id: dependencies.impact(item) for item in changes}
    blockers = {side: sum(item.level in {"warning", "error"} for item in doc.diagnostics)
                for side, doc in dependencies.docs.items()}
    limitations = [
        "The engine uses static schema definitions. Row contents, data volume, live query plans, migration ordering, and deployed application versions are outside the evidence.",
    ]
    complete = not (any(blockers.values()) or any(dependencies.issues.values()))
    if not complete:
        limitations.append("At least one snapshot has extraction warnings or unresolved dependencies. Missing objects or paths may reflect incomplete coverage.")
    unmodeled_after = not after.tables and bool(blockers["after"])
    if unmodeled_after:
        limitations.append("Table removal rules were withheld because the proposed snapshot contains no modeled tables and extraction reported warnings or errors.")
    renamed = renamed_equivalents(changes)
    effective = [
        change for change in changes if change.id not in renamed
        and not (unmodeled_after and change.kind == "table" and change.operation == "removed")
    ]
    findings = [finding for change in effective for finding in structural_rules(change, dependencies, impacts[change.id])]
    findings.extend(dependency_rules(effective, dependencies, complete))
    findings = sorted(
        {item.id: item for item in findings}.values(),
        key=lambda item: (SEVERITIES.index(item.severity), item.rule_id, item.subject.name, item.id),
    )
    counts = Counter(item.severity for item in findings)
    tables = {}
    constraints = {}
    indexes = {}
    # Include all observed affected objects even when a single finding's inline evidence is bounded.
    subjects = [entry.subject for entry in findings]
    subjects.extend(subject_for(change, dependencies) for change in changes)
    subjects.extend(ref for impact in impacts.values() for ref in impact.objects)
    subjects.extend(ref for entry in findings for ref in entry.evidence.related)
    for ref in sorted(subjects, key=lambda item: item.side == "after"):
        doc = dependencies.docs[ref.side]
        if table := doc.tables.get(ref.table_id):
            tables[table.id] = object_ref(table, "table", table, ref.side)
        if ref.kind == "constraint":
            constraints[ref.id] = ref
        if ref.kind == "index":
            indexes[ref.id] = ref

    ordered = lambda group: sorted(group.values(), key=lambda item: (item.name, item.id))
    return Assessment(
        summary=RiskSummary(
            assessment=next((level for level in SEVERITIES if counts[level]), "no_rules_triggered"),
            total_findings=len(findings),
            severity_counts=SeverityCounts(**{level: counts[level] for level in SEVERITIES}),
            affected_tables=ordered(tables), affected_constraints=ordered(constraints), affected_indexes=ordered(indexes),
            critical_finding_ids=[item.id for item in findings if item.severity == "critical"],
            recommended_actions=list(dict.fromkeys(item.mitigation for item in findings)),
            coverage=Coverage(
                before_blocking_diagnostics=blockers["before"], after_blocking_diagnostics=blockers["after"],
                before_graph_issues=dependencies.issues["before"], after_graph_issues=dependencies.issues["after"],
                limitations=limitations,
            ),
        ),
        findings=findings,
        features=features_from_changes(before, after, changes, dependencies, impacts),
    )
