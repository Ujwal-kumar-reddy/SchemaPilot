from dataclasses import dataclass

from ..intelligence.compare import compare_schemas
from ..intelligence.schema import SchemaDocument, Table
from .sql import Unsupported, canonical_fragment, compile_sql, qualified, quote


@dataclass(frozen=True)
class Plan:
    sql: str
    statements: int


def type_of(column):
    if not column.data_type or column.generated or column.properties or column.nullable is None:
        raise Unsupported("A column has an unresolved type, generated value, collation or nullability.")
    return canonical_fragment(column.data_type, "dtype")


def default_of(column):
    return canonical_fragment(column.default, "literal") if column.default is not None else None


def column_ddl(column):
    dtype = type_of(column)
    default = default_of(column)
    return quote(column.name) + " " + dtype + (f" DEFAULT {default}" if default is not None else "") + (
        "" if column.nullable else " NOT NULL"
    )


def columns(names):
    return "(" + ", ".join(map(quote, names)) + ")"


def constraint_ddl(item):
    prefix = "CONSTRAINT " + quote(item.name) + " " if item.name else ""
    if item.kind == "foreign_key":
        if item.target_schema != "public" or not item.target_table:
            raise Unsupported("A foreign key target is unresolved or outside the public schema.")
        target = qualified(item.target_table)
        remote = columns(item.target_columns) if item.target_columns else ""
        raw = f"{prefix}FOREIGN KEY {columns(item.columns)} REFERENCES {target}{remote}"
        if item.options:
            raw += " " + " ".join(item.options)
    elif item.options:
        raise Unsupported("Advanced constraint modifiers require manual review.")
    elif item.kind == "check":
        if not item.expression:
            raise Unsupported("A CHECK condition could not be resolved.")
        raw = f"{prefix}CHECK ({item.expression})"
    else:
        kind = {"primary_key": "PRIMARY KEY", "unique": "UNIQUE"}[item.kind]
        raw = f"{prefix}{kind} {columns(item.columns)}"
    return canonical_fragment(raw, "constraint")


def index_ddl(table, item):
    plain_columns = item.terms and len(item.terms) == len(item.columns)
    if (not plain_columns or item.predicate or item.include or item.options
            or item.method not in {None, "btree"} or item.unique is None):
        raise Unsupported("Only ordinary named B-tree indexes over simple columns are supported.")
    raw = f"CREATE {'UNIQUE ' if item.unique else ''}INDEX {quote(item.name)} ON {qualified(table.name)} ({', '.join(item.terms)})"
    compiled = compile_sql(raw)
    if len(compiled) != 1:
        raise Unsupported("An index definition must compile to one supported statement.")
    return compiled[0].sql


def table_ddl(table):
    if table.schema_name != "public" or table.properties or not table.columns:
        raise Unsupported("Only ordinary tables with explicit columns in the public schema are supported.")
    definitions = [column_ddl(col) for col in sorted(table.columns.values(), key=lambda col: (col.ordinal, col.name))]
    return f"CREATE TABLE {qualified(table.name)} ({', '.join(definitions)})"


def table_plan(document):
    if document.dialect != "postgres" or set(document.namespaces) - {"public"}:
        raise Unsupported("Only PostgreSQL snapshots in the public schema are supported.")
    if document.diagnostics:
        blocking = any(item.level != "info" or item.code != "outside_structure" for item in document.diagnostics)
        if blocking:
            raise Unsupported("A snapshot has incomplete extraction. Resolve the diagnostics before drafting.")
    if any(table.source.language != "sql" or table.orm_relationships for table in document.tables.values()):
        raise Unsupported("Use PostgreSQL SQL snapshots for exact sandbox comparison.")
    return dict(sorted((table.name, table) for table in document.tables.values()))


def make_plan(statements):
    sql = ";\n".join(statements) + (";\n" if statements else "")
    compiled = compile_sql(sql)
    return Plan(";\n".join(item.sql for item in compiled) + (";\n" if compiled else ""), len(compiled))


def seed(document):
    tables = table_plan(document)
    table_commands = [table_ddl(table) for table in tables.values()]
    primary = []
    indexes = []
    foreign = []
    for table in tables.values():
        for item in sorted(table.constraints.values(), key=constraint_ddl):
            if item.kind == "foreign_key":
                foreign.append(f"ALTER TABLE {qualified(table.name)} ADD {constraint_ddl(item)}")
            else:
                primary.append(f"ALTER TABLE {qualified(table.name)} ADD {constraint_ddl(item)}")
        indexes.extend(index_ddl(table, item) for item in sorted(table.indexes.values(), key=lambda item: item.name))
    return make_plan([*table_commands, *primary, *indexes, *foreign])


def type_family(dtype):
    if dtype in {"smallint", "integer", "bigint"}:
        return "integer"
    if dtype == "text" or dtype.startswith("character"):
        return "text"
    if dtype.startswith("numeric"):
        return "numeric"
    return dtype


def generate(before: SchemaDocument, target: SchemaDocument, comparison=None) -> Plan:
    old = table_plan(before)
    new = table_plan(target)
    # Fail closed on unsupported definitions in either snapshot. They may affect execution dependencies.
    seed(before)
    seed(target)
    comparison = compare_schemas(before, target) if comparison is None else comparison
    if not comparison:
        return Plan("", 0)
    retained = sorted(old.keys() & new.keys())
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    old_constraints = {name: {constraint_ddl(item): item for item in table.constraints.values()} for name, table in old.items()}
    new_constraints = {name: {constraint_ddl(item): item for item in table.constraints.values()} for name, table in new.items()}
    changed_types = {
        name: {field for field in old[name].columns.keys() & new[name].columns.keys()
               if type_of(old[name].columns[field]) != type_of(new[name].columns[field])}
        for name in retained
    }
    replaced_keys = {
        name for name in retained if any(
            item.kind in {"primary_key", "unique"} and ddl not in new_constraints[name]
            for ddl, item in old_constraints[name].items()
        ) or any(item.unique and (key not in new[name].indexes or index_ddl(old[name], item) != index_ddl(new[name], new[name].indexes[key]))
                 for key, item in old[name].indexes.items())
    }
    drop_fk, remove_objects, modify, add_objects, add_fk = [], [], [], [], []

    for name, table in old.items():
        for ddl, item in sorted(old_constraints[name].items()):
            dependent_change = item.kind == "foreign_key" and (
                bool(set(item.columns) & changed_types.get(name, set()))
                or bool(set(item.target_columns) & changed_types.get(item.target_table, set()))
                or not item.target_columns and bool(changed_types.get(item.target_table))
                or item.target_table in replaced_keys
            )
            if name in removed and item.kind != "foreign_key":
                continue
            if ddl in new_constraints.get(name, {}) and not dependent_change:
                continue
            if not item.name:
                # A removed table's outbound FK can disappear with the table unless it blocks
                # a second removed table. Require explicit names for that ordering case.
                if name in removed and item.target_table not in removed:
                    continue
                raise Unsupported("A changed or reordered constraint has no explicit name. Resolve its database identity first.")
            operation = f"ALTER TABLE {qualified(table.name)} DROP CONSTRAINT {quote(item.name)} RESTRICT"
            if item.kind == "foreign_key":
                drop_fk.append(operation)
                if dependent_change and ddl in new_constraints.get(name, {}):
                    add_fk.append(f"ALTER TABLE {qualified(name)} ADD {ddl}")
            else:
                remove_objects.append(operation)

    for name in retained:
        prior, proposed = old[name], new[name]
        prefix = f"ALTER TABLE {qualified(name)}"
        old_indexes = {key: index_ddl(prior, item) for key, item in prior.indexes.items()}
        new_indexes = {key: index_ddl(proposed, item) for key, item in proposed.indexes.items()}
        remove_objects.extend(f"DROP INDEX {qualified(key)} RESTRICT" for key, ddl in sorted(old_indexes.items())
                              if new_indexes.get(key) != ddl)
        add_objects.extend(ddl for key, ddl in sorted(new_indexes.items()) if old_indexes.get(key) != ddl)
        modify.extend(f"{prefix} DROP COLUMN {quote(field)} RESTRICT" for field in sorted(prior.columns.keys() - proposed.columns.keys()))
        for col in sorted(proposed.columns.values(), key=lambda entry: (entry.ordinal, entry.name)):
            prev = prior.columns.get(col.name)
            if prev is None:
                modify.append(f"{prefix} ADD COLUMN {column_ddl(col)}")
                continue
            alter = f"{prefix} ALTER COLUMN {quote(col.name)}"
            prev_default, next_default = default_of(prev), default_of(col)
            if col.name in changed_types[name]:
                orig, dest = type_of(prev), type_of(col)
                if type_family(orig) != type_family(dest):
                    raise Unsupported("This type conversion needs a human-authored cast and cannot be generated automatically.")
                if prev_default is not None:
                    modify.append(f"{alter} DROP DEFAULT")
                modify.append(f"{alter} TYPE {dest}")
                if next_default is not None:
                    modify.append(f"{alter} SET DEFAULT {next_default}")
            elif prev_default != next_default:
                modify.append(f"{alter} DROP DEFAULT" if next_default is None else f"{alter} SET DEFAULT {next_default}")
            if prev.nullable != col.nullable:
                modify.append(f"{alter} {'DROP' if col.nullable else 'SET'} NOT NULL")

    for name, table in new.items():
        for ddl, item in sorted(new_constraints[name].items()):
            if ddl not in old_constraints.get(name, {}):
                (add_fk if item.kind == "foreign_key" else add_objects).append(f"ALTER TABLE {qualified(name)} ADD {ddl}")
        if name in added:
            add_objects.extend(index_ddl(table, item) for item in sorted(table.indexes.values(), key=lambda item: item.name))

    return make_plan([
        *drop_fk, *remove_objects, *(f"DROP TABLE {qualified(name)} RESTRICT" for name in removed),
        *(table_ddl(new[name]) for name in added), *modify, *add_objects, *add_fk,
    ])
