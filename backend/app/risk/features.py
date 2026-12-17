from ..intelligence.schema import SchemaDocument
from .changes import Change, structural_changes
from .dependencies import Dependencies
from .schema import FeatureVector


def extract_features(before: SchemaDocument, after: SchemaDocument) -> FeatureVector:
    """Stable training/inference entry point over normalized pre-deployment evidence."""
    changes = structural_changes(before, after)
    dependencies = Dependencies(before, after)
    return features_from_changes(before, after, changes, dependencies,
                                 {item.id: dependencies.impact(item) for item in changes})


def features_from_changes(before, after, changes: list[Change], dependencies, impacts) -> FeatureVector:
    retained_columns = [item for item in changes if item.kind == "column"]
    paired = [item for item in retained_columns if item.operation == "modified"]
    new_tables = after.tables.keys() - before.tables.keys()
    removed_tables = before.tables.keys() - after.tables.keys()
    fk_ids = {
        definition["id"] for item in changes if item.constraint == "foreign_key"
        for definition in (item.before, item.after) if definition
    }
    for doc, ids in [(before, removed_tables), (after, new_tables)]:
        fk_ids.update(item.id for table in ids for item in doc.tables[table].constraints.values() if item.kind == "foreign_key")
    dependent_ids = set()
    edges = set()
    for item in changes:
        impact = impacts[item.id]
        dependent_ids.update(obj.id for obj in impact.objects)
        for path in impact.paths:
            edges.update(path.relationship_ids)
            if path.kind == "foreign_key":
                fk_ids.update(path.relationship_ids)

    type_changes = sum(item.type_changed for item in paired)
    null_changes = sum(
        item.before["nullable"] is not None and item.after["nullable"] is not None
        and item.before["nullable"] != item.after["nullable"] for item in paired
    )
    compatibility = sum(
        (item.operation == "removed" and item.kind in {"table", "column"})
        or item.type_changed or item.tightened or item.removed_default or item.required_addition
        for item in changes
    )
    return FeatureVector(
        affected_tables=len({item.table_id for item in changes}),
        removed_columns=sum(item.operation == "removed" for item in retained_columns)
        + sum(len(before.tables[key].columns) for key in removed_tables),
        modified_columns=len(paired),
        added_columns=sum(item.operation == "added" for item in retained_columns)
        + sum(len(after.tables[key].columns) for key in new_tables),
        removed_indexes=sum(item.kind == "index" and item.operation == "removed" for item in changes)
        + sum(len(before.tables[key].indexes) for key in removed_tables),
        modified_constraints=sum(item.kind == "constraint" and item.operation == "modified" for item in changes),
        affected_foreign_keys=len(fk_ids),
        dependent_objects=len(dependent_ids),
        destructive_operations=sum(item.operation == "removed" and item.kind in {"table", "column", "constraint", "index"} for item in changes),
        known_type_changes=type_changes,
        unresolved_type_comparisons=sum(None in item.types for item in paired),
        tightened_nullability=sum(item.tightened for item in paired),
        unresolved_nullability_comparisons=sum(item.before["nullable"] is None or item.after["nullable"] is None for item in paired),
        removed_defaults=sum(item.removed_default for item in paired),
        required_columns_added=sum(item.required_addition for item in retained_columns),
        contains_type_conversion=int(type_changes > 0),
        contains_nullability_change=int(null_changes > 0),
        backward_compatibility_signals=compatibility,
        structural_operations=sum(
            item.kind != "table" or item.operation != "modified"
            or {key: value for key, value in item.before.items() if key != "changed_members"}
            != {key: value for key, value in item.after.items() if key != "changed_members"}
            for item in changes
        ),
        dependency_hops=len(edges),
    )
