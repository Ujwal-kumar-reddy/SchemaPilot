from pydantic import BaseModel

from .schema import Finding, SchemaDocument, Table, identifier


def definition(model: BaseModel | None) -> dict | None:
    if model is None:
        return None
    return model.model_dump(mode="json", exclude={"source"})


def finding(kind, name, table_id, object_id, before, after, *, force=False):
    previous, current = definition(before), definition(after)
    if previous == current and not force:
        return None
    change = "added" if before is None else "removed" if after is None else "modified"
    return Finding(
        id=identifier(kind, object_id, change), change=change, object_type=kind,
        name=name, table_id=table_id, previous=previous, current=current,
        sources=[item.source for item in (before, after) if item is not None],
        description=f"{kind.capitalize()} {name} was {change}.",
    )


def table_definition(table: Table | None):
    if table is None:
        return None
    return table.model_copy(update={"columns": {}, "constraints": {}, "indexes": {}, "orm_relationships": []})


def objects(table: Table | None):
    return {} if table is None else {
        **{("column", item.id): item for item in table.columns.values()},
        **{("constraint", item.id): item for item in table.constraints.values()},
        **{("index", item.id): item for item in table.indexes.values()},
        **{("relationship", item.id): item for item in table.orm_relationships},
    }


def compare_schemas(before: SchemaDocument, after: SchemaDocument) -> list[Finding]:
    findings = []
    for key in sorted(before.namespaces.keys() | after.namespaces.keys()):
        old, new = before.namespaces.get(key), after.namespaces.get(key)
        change = finding("schema", key, None, (new or old).id, old, new)
        if change:
            findings.append(change)

    for key in sorted(before.tables.keys() | after.tables.keys()):
        old, new = before.tables.get(key), after.tables.get(key)
        table = new or old
        name = f"{table.schema_name}.{table.name}"
        children = []
        previous, current = objects(old), objects(new)
        for object_key in sorted(previous.keys() | current.keys()):
            kind, object_id = object_key
            prior, now = previous.get(object_key), current.get(object_key)
            entry = now or prior
            label = entry.name or getattr(entry, "kind", kind).replace("_", " ")
            changed = finding(kind, f"{name}.{label}", key, object_id, prior, now)
            if changed:
                children.append(changed)
        if old and new:
            change = finding("table", name, key, key, table_definition(old), table_definition(new), force=bool(children))
            if change and children:
                change.previous = (change.previous or {}) | {"changed_members": [item.id for item in children]}
                change.current = (change.current or {}) | {"changed_members": [item.id for item in children]}
        else:
            change = finding("table", name, key, key, table_definition(old), table_definition(new))
        if change:
            findings.append(change)
        findings.extend(children)
    return findings
