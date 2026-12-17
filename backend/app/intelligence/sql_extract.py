from sqlglot import exp

from .schema import (
    Column, Constraint, Index, SchemaDocument, Source, Table, add_namespace, add_table, identifier,
    make_table, note, table_id,
)
from .sql_parser import ParsedStatement


def name(node) -> str:
    if isinstance(node, exp.Identifier):
        return node.name if node.args.get("quoted") else node.name.lower()
    return name(node.this) if isinstance(node, (exp.Column, exp.Table, exp.Ordered)) else ""


def sql(node: exp.Expr) -> str:
    def fold(item):
        if isinstance(item, exp.Identifier) and not item.args.get("quoted"):
            item.set("this", item.name.lower())
        return item
    return node.transform(fold).sql(dialect="postgres", comments=False)


def qualified(node: exp.Expr) -> tuple[str, str] | None:
    if isinstance(node, exp.Table) and name(node) and not node.args.get("catalog"):
        return name(node.args.get("db")) or "public", name(node)
    return None


def column_names(expressions) -> list[str]:
    return list(dict.fromkeys(
        name(column) for expression in expressions for column in expression.find_all(exp.Column)
        if name(column)
    ))


def constraint_identity(table: Table, constraint: Constraint) -> str:
    if constraint.name:
        return identifier(table.id, "constraint", constraint.name)
    seed = [constraint.kind, *constraint.columns]
    if constraint.kind == "check":
        seed.append(constraint.expression or "")
    if constraint.kind == "foreign_key":
        seed.extend([constraint.target_id or "", *constraint.target_columns])
    return identifier(table.id, "constraint", *seed)


class Extractor:
    def __init__(self, document: SchemaDocument, source: Source):
        self.document = document
        self.source = source

    def issue(self, message: str, code="unsupported_sql", level="warning"):
        note(self.document, self.source, code, message, level)

    def table_for(self, node, if_exists=False):
        parts = qualified(node)
        table = self.document.tables.get(table_id(*parts)) if parts else None
        if table is None and not if_exists:
            self.issue("The statement refers to a table outside the extracted definition.", "missing_table")
        return table

    def apply(self, tree: exp.Expr):
        kind = tree.args.get("kind")
        if isinstance(tree, exp.Create) and kind == "TABLE":
            self.create_table(tree)
        elif isinstance(tree, exp.Create) and kind == "SCHEMA":
            schema = tree.this
            namespace = name(schema.args.get("db")) if isinstance(schema, exp.Table) else ""
            if namespace and not schema.args.get("catalog"):
                add_namespace(self.document, namespace, self.source)
                if tree.args.get("properties"):
                    self.issue("CREATE SCHEMA options are outside structural extraction.")
            else:
                self.issue("CREATE SCHEMA needs an explicit schema name.")
        elif isinstance(tree, exp.Create) and kind == "INDEX":
            self.create_index(tree)
        elif isinstance(tree, exp.Alter) and kind == "TABLE":
            table = self.table_for(tree.this, tree.args.get("exists"))
            if table is not None:
                for action in tree.args.get("actions") or []:
                    self.alter_table(table, action)
                if tree.args.get("options") or tree.args.get("check") or tree.args.get("not_valid") or tree.args.get("only"):
                    self.issue("One or more ALTER TABLE modifiers are not modeled.")
        elif isinstance(tree, exp.Alter) and kind == "INDEX":
            self.alter_index(tree)
        elif isinstance(tree, exp.Drop) and kind in {"TABLE", "INDEX"}:
            self.drop(tree)
        elif isinstance(tree, (exp.Select, exp.Insert, exp.Update, exp.Delete, exp.Query, exp.Comment)):
            self.issue("The statement does not contribute to the extracted structure.", "outside_structure", "info")
        else:
            label = str(kind or type(tree).__name__)[:70]
            self.issue(f"Statement form {label} is outside supported structural extraction.")

    def create_table(self, tree: exp.Create):
        schema = tree.this
        parts = qualified(schema.this) if isinstance(schema, exp.Schema) else None
        if not parts or tree.args.get("expression") or tree.args.get("clone"):
            self.issue("CREATE TABLE requires explicit columns and does not support query-derived definitions.")
            return
        table = make_table(*parts, self.source)
        if table.id in self.document.tables:
            if not tree.args.get("exists"):
                self.issue("A table with this identity is already defined.", "duplicate_definition")
            return
        if tree.args.get("properties"):
            table.properties.append(sql(tree.args["properties"]))
            self.issue("CREATE TABLE options were retained as text. Inheritance, partitioning, and storage semantics were not applied.")
        add_table(self.document, table)
        for element in schema.expressions:
            if isinstance(element, exp.ColumnDef):
                self.add_column(table, element)
        for element in schema.expressions:
            if not isinstance(element, exp.ColumnDef):
                self.constraint(table, element)
        self.primary_nullability(table)

    def primary_nullability(self, table):
        for constraint in table.constraints.values():
            if constraint.kind == "primary_key":
                for key in constraint.columns:
                    if key in table.columns:
                        table.columns[key].nullable = False

    def add_column(self, table: Table, node: exp.ColumnDef):
        key = name(node.this)
        dtype = node.args.get("kind")
        if not key or not isinstance(dtype, exp.DataType):
            self.issue("Column name or type could not be resolved.")
            return
        if key in table.columns:
            if not node.args.get("exists"):
                self.issue("A column with this identity is already defined.", "duplicate_definition")
            return
        data_type = sql(dtype)
        implicit_not_null = data_type.upper() in {"SERIAL", "SMALLSERIAL", "BIGSERIAL"}
        column = Column(
            id=identifier(table.id, "column", key), name=key, data_type=data_type,
            ordinal=max((item.ordinal for item in table.columns.values()), default=0) + 1,
            nullable=not implicit_not_null, source=self.source,
        )
        table.columns[key] = column
        for wrapper in node.args.get("constraints") or []:
            kind = wrapper.kind
            if isinstance(kind, exp.NotNullColumnConstraint):
                column.nullable = bool(kind.args.get("allow_null"))
            elif isinstance(kind, exp.DefaultColumnConstraint) and kind.this is not None:
                column.default = sql(kind.this)
            elif isinstance(kind, (exp.GeneratedAsIdentityColumnConstraint, exp.ComputedColumnConstraint)):
                column.generated = sql(kind)
                if isinstance(kind, exp.GeneratedAsIdentityColumnConstraint):
                    column.nullable = False
            elif isinstance(kind, exp.CollateColumnConstraint):
                column.properties.append(sql(kind))
            else:
                self.constraint(table, kind, [key], name(wrapper.this) or None)
        self.primary_nullability(table)

    def constraint(self, table: Table, node, local=None, explicit_name=None):
        if isinstance(node, exp.Constraint):
            for child in node.expressions:
                self.constraint(table, child, local, name(node.this) or explicit_name)
            return
        columns = local or []
        details = {}
        if isinstance(node, (exp.PrimaryKey, exp.PrimaryKeyColumnConstraint)):
            kind = "primary_key"
            columns = columns or [name(key) for key in node.expressions]
        elif isinstance(node, exp.UniqueColumnConstraint):
            kind = "unique"
            if isinstance(node.this, exp.Schema) and node.this.this:
                explicit_name = explicit_name or name(node.this.this) or None
            columns = columns or ([name(key) for key in node.this.expressions] if isinstance(node.this, exp.Schema) else [])
        elif isinstance(node, exp.CheckColumnConstraint) and node.this is not None:
            kind = "check"
            columns = list(dict.fromkeys([*columns, *column_names([node.this])]))
            details["expression"] = sql(node.this)
        elif isinstance(node, (exp.Reference, exp.ForeignKey)):
            kind = "foreign_key"
            reference = node if isinstance(node, exp.Reference) else node.args.get("reference")
            target = reference.this if isinstance(reference, exp.Reference) else None
            parts = qualified(target.this if isinstance(target, exp.Schema) else target)
            if not parts:
                self.issue("A foreign key target could not be resolved.", "unresolved_reference")
                return
            columns = columns or [name(key) for key in node.expressions]
            details.update(
                target_id=table_id(*parts), target_schema=parts[0], target_table=parts[1],
                target_columns=[name(key) for key in target.expressions] if isinstance(target, exp.Schema) else [],
                options=[str(value) for value in reference.args.get("options") or []],
            )
        else:
            self.issue(f"Table or column constraint form {type(node).__name__} is unsupported.")
            return
        if (kind != "check" and not columns) or any(not key for key in columns) or "" in details.get("target_columns", []):
            self.issue("A constraint column specification could not be resolved.")
            return
        if kind != "foreign_key":
            modifiers = [sql(option) if isinstance(option, exp.Expr) else str(option) for option in node.args.get("options") or []]
            if node.args.get("nulls") is not None:
                modifiers.append("NULLS NOT DISTINCT" if node.args["nulls"] else "NULLS DISTINCT")
            include = node.args.get("include")
            if include and any(value for value in include.args.values()):
                modifiers.append(sql(include))
            if node.args.get("enforced") is not None:
                modifiers.append(f"enforced={node.args['enforced']}")
            details["options"] = modifiers
        constraint = Constraint(
            id="", kind=kind, name=explicit_name, columns=columns, source=self.source, **details,
        )
        constraint.id = constraint_identity(table, constraint)
        if constraint.id in table.constraints:
            self.issue("Two constraints have the same extracted identity.", "duplicate_definition")
            return
        table.constraints[constraint.id] = constraint
        self.primary_nullability(table)

    def create_index(self, tree: exp.Create):
        node = tree.this
        if not isinstance(node, exp.Index) or not name(node.this):
            self.issue("CREATE INDEX requires a supported, explicitly named index definition.")
            return
        table = self.table_for(node.args.get("table"))
        params = node.args.get("params")
        if table is None or not isinstance(params, exp.IndexParameters):
            if table is not None:
                self.issue("Index parameters could not be resolved.")
            return
        key = name(node.this)
        if self.find_index(table.schema_name, key):
            if not tree.args.get("exists"):
                self.issue("An index with this schema and name is already defined.", "duplicate_definition")
            return
        terms = params.args.get("columns") or []
        include = [name(entry) for entry in params.args.get("include") or []]
        predicate = params.args.get("where")
        condition = predicate.this if isinstance(predicate, exp.Where) else predicate
        method = params.args.get("using")
        index = Index(
            id=identifier("index", table.schema_name, key), name=key,
            unique=bool(tree.args.get("unique")), terms=[sql(term) for term in terms],
            columns=list(dict.fromkeys(column_names([*terms, *([condition] if condition is not None else [])]) + include)),
            include=include, method=sql(method) if method is not None else "btree",
            predicate=sql(condition) if condition is not None else None, source=self.source,
        )
        remaining = {
            k: v for k, v in params.args.items()
            if k not in {"columns", "include", "where", "using"} and v is not False and v is not None and v != []
        }
        if remaining:
            index.options.append(sql(exp.IndexParameters(**{key: value.copy() if isinstance(value, exp.Expr) else value for key, value in remaining.items()})))
            self.issue("Additional index parameters were retained as text.")
        table.indexes[key] = index

    def find_index(self, schema, key):
        return next((table for table in self.document.tables.values() if table.schema_name == schema and key in table.indexes), None)

    def alter_index(self, tree: exp.Alter):
        parts = qualified(tree.this)
        table = self.find_index(*parts) if parts else None
        if table is None:
            if not tree.args.get("exists"):
                self.issue("The index could not be located in the extracted structure.", "missing_index")
            return
        key = parts[1]
        for action in tree.args.get("actions") or []:
            if isinstance(action, exp.AlterRename) and name(action.this):
                target = name(action.this)
                if self.find_index(table.schema_name, target):
                    self.issue("The renamed index would collide with an existing index.", "duplicate_definition")
                    continue
                index = table.indexes.pop(key)
                index.id, index.name, index.source = identifier("index", table.schema_name, target), target, self.source
                table.indexes[target] = index
                key = target
            elif isinstance(action, exp.AlterSet) and action.expressions:
                index = table.indexes[key]
                updated = {str(value).split("=", 1)[0].strip(): str(value) for value in index.options}
                for value in action.expressions:
                    updated[sql(value.this)] = sql(value)
                index.options = [updated[key] for key in sorted(updated)]
                index.source = self.source
            else:
                self.issue(f"ALTER INDEX action {type(action).__name__} is unsupported.")

    def alter_table(self, table: Table, action):
        if isinstance(action, exp.ColumnDef):
            self.add_column(table, action)
        elif isinstance(action, exp.AddConstraint):
            for element in action.expressions:
                self.constraint(table, element)
        elif isinstance(action, exp.AlterColumn):
            self.alter_column(table, action)
        elif isinstance(action, exp.RenameColumn):
            self.rename_column(table, name(action.this), name(action.args.get("to")))
        elif isinstance(action, exp.AlterRename) and isinstance(action.this, exp.Table):
            self.rename_table(table, name(action.this))
        elif isinstance(action, exp.Drop):
            for entry in action.args.get("tables") or []:
                key = name(entry)
                if action.kind == "COLUMN":
                    self.drop_column(table, key, action)
                elif action.kind == "CONSTRAINT":
                    existing = next((c for c in table.constraints.values() if c.name == key), None)
                    if existing:
                        del table.constraints[existing.id]
                        if existing.kind in {"primary_key", "unique"}:
                            self.issue("DROP CONSTRAINT was recorded. Effects on foreign keys and implicit indexes are not replayed.")
                    elif not action.args.get("exists"):
                        self.issue("The named constraint was not present.", "missing_constraint")
                else:
                    self.issue(f"ALTER TABLE DROP {action.kind} is unsupported.")
        else:
            self.issue(f"ALTER TABLE action {type(action).__name__} is unsupported.")

    def alter_column(self, table, action):
        key = name(action.this)
        column = table.columns.get(key)
        if column is None:
            self.issue("The altered column was not present.", "missing_column")
            return
        dtype, default = action.args.get("dtype"), action.args.get("default")
        nullable = action.args.get("allow_null")
        extra = {
            key for key, value in action.args.items()
            if key not in {"this", "dtype", "default", "allow_null", "drop", "using", "collate"}
            and value is not False and value is not None and value != []
        }
        if extra:
            self.issue("One or more ALTER COLUMN modifiers are not modeled.")
            return
        if dtype is not None:
            column.data_type = sql(dtype)
            if isinstance(action.args.get("collate"), exp.Expr):
                column.properties = [x for x in column.properties if not x.startswith("COLLATE ")]
                column.properties.append(f"COLLATE {sql(action.args['collate'])}")
        elif default is not None:
            column.default = sql(default)
        elif nullable is not None:
            if nullable and any(c.kind == "primary_key" and key in c.columns for c in table.constraints.values()):
                self.issue("Primary-key columns cannot be made nullable by this extraction.", "invalid_alter")
                return
            column.nullable = nullable
        elif action.args.get("drop"):
            column.default = None
        else:
            self.issue("The ALTER COLUMN action could not be resolved.")
            return
        column.source = self.source

    def rename_column(self, table, old, new):
        if not new or old not in table.columns or new in table.columns:
            self.issue("The column rename could not be resolved.", "invalid_alter")
            return
        if any(old in c.columns and c.kind == "check" for c in table.constraints.values()) or any(
            old in index.columns for index in table.indexes.values()
        ):
            self.issue("Column rename with dependent check or index expressions is unsupported.")
            return
        column = table.columns.pop(old)
        column.id, column.name, column.source = identifier(table.id, "column", new), new, self.source
        table.columns[new] = column
        for related in self.document.tables.values():
            for constraint in list(related.constraints.values()):
                columns = [new if key == old else key for key in constraint.columns] if table is related else constraint.columns
                target = [new if key == old else key for key in constraint.target_columns] if constraint.target_id == table.id else constraint.target_columns
                if columns != constraint.columns or target != constraint.target_columns:
                    del related.constraints[constraint.id]
                    constraint.columns, constraint.target_columns, constraint.source = columns, target, self.source
                    constraint.id = constraint_identity(related, constraint)
                    related.constraints[constraint.id] = constraint

    def rename_table(self, table, new):
        new_id = table_id(table.schema_name, new)
        if not new or new_id in self.document.tables:
            self.issue("The table rename could not be resolved.", "invalid_alter")
            return
        previous = table.id
        del self.document.tables[previous]
        table.id, table.name, table.source = new_id, new, self.source
        self.document.tables[new_id] = table
        for column in table.columns.values():
            column.id = identifier(new_id, "column", column.name)
        for related in self.document.tables.values():
            for constraint in list(related.constraints.values()):
                if related is table or constraint.target_id == previous:
                    del related.constraints[constraint.id]
                    if constraint.target_id == previous:
                        constraint.target_id, constraint.target_table = new_id, new
                        constraint.source = self.source
                    constraint.id = constraint_identity(related, constraint)
                    related.constraints[constraint.id] = constraint

    def drop_column(self, table, key, action):
        if key not in table.columns:
            if not action.args.get("exists"):
                self.issue("The dropped column was not present.", "missing_column")
            return
        primary = any(c.kind == "primary_key" and key in c.columns for c in table.constraints.values())
        dependent = [
            (other, c) for other in self.document.tables.values() for c in other.constraints.values()
            if c.target_id == table.id and (key in c.target_columns or (primary and not c.target_columns))
            and not (other is table and key in c.columns)
        ]
        if dependent and not action.args.get("cascade"):
            self.issue("DROP COLUMN is blocked by an extracted foreign key.", "dependent_object")
            return
        for other, constraint in dependent:
            del other.constraints[constraint.id]
        del table.columns[key]
        table.constraints = {i: c for i, c in table.constraints.items() if key not in c.columns}
        table.indexes = {i: idx for i, idx in table.indexes.items() if key not in idx.columns}

    def drop(self, tree):
        parts = [qualified(node) for node in tree.args.get("tables") or []]
        if not parts or any(part is None for part in parts):
            self.issue("One or more DROP targets could not be resolved.")
            return
        if tree.kind == "INDEX":
            for namespace, key in parts:
                table = self.find_index(namespace, key)
                if table:
                    del table.indexes[key]
                elif not tree.args.get("exists"):
                    self.issue("The index to drop was not present.", "missing_index")
            return
        ids = {table_id(*part) for part in parts}
        if not ids.issubset(self.document.tables) and not tree.args.get("exists"):
            self.issue("At least one table in DROP was not present.", "missing_table")
            return
        dependent = [
            (table, c) for table in self.document.tables.values() if table.id not in ids
            for c in table.constraints.values() if c.target_id in ids
        ]
        if dependent and not tree.args.get("cascade"):
            self.issue("DROP TABLE is blocked by an extracted foreign key.", "dependent_object")
            return
        for table, constraint in dependent:
            del table.constraints[constraint.id]
        for key in ids:
            self.document.tables.pop(key, None)


def apply_sql(document: SchemaDocument, statement: ParsedStatement) -> None:
    Extractor(document, statement.source).apply(statement.tree)
