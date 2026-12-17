import ast
from dataclasses import dataclass
import re

from .schema import (
    Column, Constraint, Index, ORMRelationship, SchemaDocument, Source, Table, add_table, identifier, make_table, note, table_id,
)
from .sql_extract import constraint_identity

SQL_TYPES = {
    "Integer": "INTEGER", "BigInteger": "BIGINT", "SmallInteger": "SMALLINT", "String": "VARCHAR",
    "Unicode": "VARCHAR", "Text": "TEXT", "Boolean": "BOOLEAN", "UUID": "UUID", "Uuid": "UUID",
    "Numeric": "DECIMAL", "Float": "FLOAT", "Date": "DATE", "DateTime": "TIMESTAMP",
    "Time": "TIME", "JSON": "JSON", "JSONB": "JSONB", "LargeBinary": "BYTEA",
}
INFERRED = {"int": "INTEGER", "str": "VARCHAR", "bool": "BOOLEAN", "float": "FLOAT", "bytes": "BYTEA"}
DB_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9$]*")


def literal(node):
    return node.value if isinstance(node, ast.Constant) else None


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = dotted(node.value)
        return f"{prefix}.{node.attr}" if prefix else ""
    return ""


def assignments(body):
    for node in body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            yield node.targets[0].id, node.value, None, node.lineno
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            yield node.target.id, node.value, node.annotation, node.lineno


def annotation_target(node):
    if isinstance(node, ast.Subscript) and dotted(node.value).rsplit(".", 1)[-1] in {"list", "set", "Sequence", "Optional"}:
        return annotation_target(node.slice)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        if isinstance(node.left, ast.Constant) and node.left.value is None:
            return annotation_target(node.right)
        if isinstance(node.right, ast.Constant) and node.right.value is None:
            return annotation_target(node.left)
    value = literal(node) if isinstance(node, ast.Constant) else dotted(node)
    return value if isinstance(value, str) and DB_NAME.fullmatch(value) else None


@dataclass
class StaticORM:
    document: SchemaDocument
    origin: Source
    imports: dict[str, str]

    def source(self, line):
        return self.origin.model_copy(update={"line": line})

    def warn(self, line, message):
        note(self.document, self.source(line), "orm_unresolved", message)

    def symbol(self, node):
        raw = dotted(node)
        first, _, rest = raw.partition(".")
        imported = self.imports.get(first)
        return (imported + (("." + rest) if rest else "")).rsplit(".", 1)[-1] if imported else ""

    def type_from(self, node):
        target = node.func if isinstance(node, ast.Call) else node
        tag = self.symbol(target)
        if tag == "ARRAY" and isinstance(node, ast.Call) and len(node.args) == 1:
            element_type = self.type_from(node.args[0])
            return f"{element_type}[]" if element_type else None
        value = SQL_TYPES.get(tag)
        if not isinstance(node, ast.Call) or value is None:
            return value
        flags = {item.arg: literal(item.value) for item in node.keywords}
        if tag in {"DateTime", "Time"} and flags.get("timezone") is True:
            return value + " WITH TIME ZONE"
        numbers = [literal(arg) for arg in node.args]
        if numbers and tag in {"String", "Unicode", "Numeric", "Float"} and all(type(n) is int and n >= 0 for n in numbers):
            return value + "(" + ", ".join(map(str, numbers)) + ")"
        return value

    def annotated(self, node):
        if not isinstance(node, ast.Subscript) or self.symbol(node.value) != "Mapped":
            return None, None
        subtype = node.slice
        if isinstance(subtype, ast.Subscript) and dotted(subtype.value).rsplit(".", 1)[-1] == "Optional":
            return INFERRED.get(dotted(subtype.slice)), True
        if isinstance(subtype, ast.BinOp) and isinstance(subtype.op, ast.BitOr):
            if isinstance(subtype.left, ast.Constant) and subtype.left.value is None:
                return INFERRED.get(dotted(subtype.right)), True
            if isinstance(subtype.right, ast.Constant) and subtype.right.value is None:
                return INFERRED.get(dotted(subtype.left)), True
            return None, None
        key = dotted(subtype)
        return INFERRED.get(key), False if key in INFERRED else None

    def put_constraint(self, table, kind, line, columns, **kwargs):
        item = Constraint(id="", kind=kind, columns=columns, source=self.source(line), **kwargs)
        item.id = constraint_identity(table, item)
        if item.id in table.constraints:
            self.warn(line, "An ORM constraint duplicates a previously extracted constraint identity.")
            return
        table.constraints[item.id] = item

    def foreign_key(self, table, locals_, targets, line, constraint_name=None, options=None):
        parts = [value.split(".") if isinstance(value, str) else [] for value in targets]
        if not parts or any(
            len(group) not in {2, 3} or any(not DB_NAME.fullmatch(part) for part in group) for group in parts
        ):
            self.warn(line, "A ForeignKey target was not a supported literal qualified column.")
            return
        tables = {tuple(group[:-1] if len(group) == 3 else ["public", group[0]]) for group in parts}
        if len(tables) != 1 or len(locals_) != len(parts):
            self.warn(line, "A composite ForeignKey could not be resolved to a single target table.")
            return
        schema, target = tables.pop()
        self.put_constraint(
            table, "foreign_key", line, locals_, name=constraint_name, target_id=table_id(schema, target),
            target_schema=schema, target_table=target, target_columns=[group[-1] for group in parts], options=options or [],
        )

    def foreign_options(self, node, line):
        flags = {option.arg: literal(option.value) for option in node.keywords}
        options = []
        for arg, label in (("ondelete", "ON DELETE"), ("onupdate", "ON UPDATE"), ("initially", "INITIALLY"), ("match", "MATCH")):
            if isinstance(flags.get(arg), str):
                options.append(f"{label} {flags[arg]}")
            elif arg in flags:
                self.warn(line, f"ORM ForeignKey option {arg} is dynamic.")
        if type(flags.get("deferrable")) is bool:
            options.append("DEFERRABLE" if flags["deferrable"] else "NOT DEFERRABLE")
        elif "deferrable" in flags:
            self.warn(line, "ORM ForeignKey option deferrable is dynamic.")
        return options

    def put_index(self, table, key, columns, unique, line):
        if key in table.indexes:
            self.warn(line, "An ORM index duplicates a previously extracted index name.")
            return
        table.indexes[key] = Index(
            id=identifier("index", table.schema_name, key), name=key, unique=unique,
            terms=columns, columns=columns, method="btree", source=self.source(line),
        )

    def extract_column(self, table, key, call, annotation, line):
        flags = {option.arg: option.value for option in call.keywords} if call else {}
        args = list(call.args) if call else []
        explicit_name = literal(flags.get("name"))
        if args and isinstance(literal(args[0]), str):
            explicit_name = literal(args.pop(0))
        column_name = explicit_name if isinstance(explicit_name, str) else key
        if not column_name or column_name in table.columns or ("name" in flags and explicit_name is None):
            self.warn(line, "A column name is dynamic or conflicts with another column.")
            return None
        declared = args[0] if args and not (isinstance(args[0], ast.Call) and self.symbol(args[0].func) == "ForeignKey") else None
        if declared is None:
            declared = flags.get("type_")
        inferred, inferred_nullable = self.annotated(annotation)
        dtype = self.type_from(declared) if declared is not None else inferred
        primary = literal(flags.get("primary_key"))
        nullable = literal(flags.get("nullable"))
        if type(nullable) is not bool:
            nullable = None if "nullable" in flags else inferred_nullable if inferred_nullable is not None else True
        if primary is True:
            nullable = False
        default = None
        if "server_default" in flags:
            expression = flags["server_default"]
            if isinstance(expression, ast.Call) and self.symbol(expression.func) == "text" and len(expression.args) == 1:
                expression = expression.args[0]
            default = literal(expression)
            if not isinstance(default, str):
                default = None
                self.warn(line, "The server-side default is dynamic or unsupported.")
        if dtype is None or nullable is None:
            self.warn(line, "The static declaration does not resolve a column type or nullability.")
        for flag in ("primary_key", "unique", "index"):
            if flag in flags and type(literal(flags[flag])) is not bool:
                self.warn(line, f"Column option {flag} is dynamic.")
        if "default" in flags:
            note(self.document, self.source(line), "orm_client_default", "A Python-side default is outside the database default definition.", "info")
        table.columns[column_name] = Column(
            id=identifier(table.id, "column", column_name), name=column_name,
            ordinal=max((item.ordinal for item in table.columns.values()), default=0) + 1,
            data_type=dtype, nullable=nullable, default=default, source=self.source(line),
        )
        if literal(flags.get("unique")) is True and literal(flags.get("index")) is not True:
            self.put_constraint(table, "unique", line, [column_name])
        if literal(flags.get("index")) is True:
            self.put_index(table, f"ix_{table.name}_{column_name}", [column_name], literal(flags.get("unique")) is True, line)
        for arg in args:
            if isinstance(arg, ast.Call) and self.symbol(arg.func) == "ForeignKey" and arg.args:
                fk_name = next((literal(item.value) for item in arg.keywords if item.arg == "name"), None)
                self.foreign_key(table, [column_name], [literal(arg.args[0])], line, fk_name if isinstance(fk_name, str) else None, self.foreign_options(arg, line))
            elif arg is not declared:
                self.warn(line, "An ORM column argument could not be statically applied.")
        return column_name if primary is True else None

    def table_arg(self, table, node):
        line = node.lineno
        if isinstance(node, ast.Dict):
            if any(literal(key) != "schema" for key in node.keys):
                self.warn(line, "Some table options are outside static extraction.")
            return
        if not isinstance(node, ast.Call):
            self.warn(line, "A table argument is dynamic.")
            return
        kind = self.symbol(node.func)
        values = [literal(arg) for arg in node.args]
        kw = {option.arg: literal(option.value) for option in node.keywords}
        given_name = kw.get("name") if isinstance(kw.get("name"), str) else None
        if kind == "ForeignKeyConstraint" and len(node.args) == 2 and all(isinstance(arg, (ast.List, ast.Tuple)) for arg in node.args):
            columns, targets = ([literal(value) for value in arg.elts] for arg in node.args)
            if all(isinstance(column, str) for column in columns):
                self.foreign_key(table, columns, targets, line, given_name, self.foreign_options(node, line))
            else:
                self.warn(line, "A composite ForeignKey column list is dynamic.")
        elif kind in {"PrimaryKeyConstraint", "UniqueConstraint"} and values and all(isinstance(value, str) for value in values):
            self.put_constraint(table, "primary_key" if kind == "PrimaryKeyConstraint" else "unique", line, values, name=given_name)
        elif kind == "CheckConstraint" and len(values) == 1 and isinstance(values[0], str):
            self.put_constraint(table, "check", line, [], name=given_name, expression=values[0])
        elif kind == "Index" and len(values) > 1 and all(isinstance(value, str) for value in values):
            self.put_index(table, values[0], values[1:], kw.get("unique") is True, line)
        else:
            self.warn(line, "A table constraint or index is dynamic or unsupported.")

    def extract_model(self, node):
        attrs = list(assignments(node.body))
        options = {key: value for key, value, _, _ in attrs}
        if "__tablename__" not in options:
            if "__table__" in options or any(
                isinstance(expr, ast.Call) and self.symbol(expr.func) in {"mapped_column", "Column"} for _, expr, _, _ in attrs
            ):
                self.warn(node.lineno, "A class has ORM declarations but no literal declarative table name.")
            return
        table_name = literal(options["__tablename__"])
        args = options.get("__table_args__")
        if not isinstance(table_name, str) or not table_name:
            self.warn(node.lineno, "The declarative table name is dynamic.")
            return
        values = args.elts if isinstance(args, ast.Tuple) else [args] if args is not None else []
        configs = [value for value in values if isinstance(value, ast.Dict)]
        schema = "public"
        for config in configs:
            for key, value in zip(config.keys, config.values):
                if literal(key) == "schema":
                    schema = literal(value)
        if not isinstance(schema, str) or not schema:
            self.warn(node.lineno, "The declarative schema name is dynamic.")
            return
        table = make_table(schema, table_name, self.source(node.lineno))
        if table.id in self.document.tables:
            self.warn(node.lineno, "A table is already defined. The ORM declaration did not override it.")
            return
        table.model = node.name
        add_table(self.document, table)
        if len(node.bases) > 1 or "__mapper_args__" in options:
            self.warn(node.lineno, "Inherited mixin fields and dynamic mapper options are outside static extraction.")
        primary = []
        for key, value, annotation, line in attrs:
            symbol = self.symbol(value.func) if isinstance(value, ast.Call) else ""
            if symbol in {"Column", "mapped_column"} or (value is None and self.annotated(annotation)[0] is not None):
                column = self.extract_column(table, key, value, annotation, line)
                if column:
                    primary.append(column)
            elif symbol == "relationship":
                target = literal(value.args[0]) if value.args else None
                if value.args and target is None and isinstance(value.args[0], ast.Name):
                    target = value.args[0].id
                if not value.args and isinstance(annotation, ast.Subscript) and self.symbol(annotation.value) == "Mapped":
                    target = annotation_target(annotation.slice)
                if not isinstance(target, str):
                    self.warn(line, "The relationship target is dynamic or annotation-only.")
                else:
                    table.orm_relationships.append(ORMRelationship(
                        id=identifier(table.id, "orm", key), name=key, model=target, source=self.source(line),
                    ))
            elif value is None and isinstance(annotation, ast.Subscript) and self.symbol(annotation.value) == "Mapped":
                self.warn(line, "An annotation-only mapped attribute could not be resolved.")
        for value in values:
            self.table_arg(table, value)
        primaries = [entry for entry in table.constraints.values() if entry.kind == "primary_key"]
        if primary and not primaries:
            self.put_constraint(table, "primary_key", node.lineno, primary)
        for entry in primaries:
            for name in entry.columns:
                if name in table.columns:
                    table.columns[name].nullable = False


def extract_models(document: SchemaDocument, text: str, source: Source) -> None:
    try:
        root = ast.parse(text)
        if sum(1 for _ in ast.walk(root)) > 18_000:
            note(document, source, "orm_limit", "This Python file exceeds the static analysis limit.", "error")
            return
    except (SyntaxError, ValueError, RecursionError) as exc:
        origin = source.model_copy(update={"line": getattr(exc, "lineno", 1) or 1})
        note(document, origin, "orm_syntax_error", "This Python file could not be parsed statically.", "error")
        return
    imports = {}
    for node in root.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "sqlalchemy":
                    imports[alias.asname or "sqlalchemy"] = alias.name if alias.asname else "sqlalchemy"
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module and node.module.split(".")[0] == "sqlalchemy":
            imports.update({alias.asname or alias.name: f"{node.module}.{alias.name}" for alias in node.names})
    if not imports:
        note(document, source, "orm_unresolved", "This file has no explicit supported SQLAlchemy imports.")
        return
    parser = StaticORM(document, source, imports)
    before = len(document.tables)
    for node in root.body:
        if isinstance(node, ast.ClassDef):
            parser.extract_model(node)
    if before == len(document.tables):
        note(document, source, "orm_no_models", "No supported declarative table definitions were found.", "info")


def resolve_relationships(document: SchemaDocument) -> None:
    models: dict[str, list[str]] = {}
    for table in document.tables.values():
        if table.model:
            models.setdefault(table.model, []).append(table.id)
    for table in document.tables.values():
        for relationship in table.orm_relationships:
            matches = models.get(relationship.model, [])
            if len(matches) == 1:
                relationship.target_id = matches[0]
            else:
                note(document, relationship.source, "orm_unresolved", "The target model was missing or ambiguous in the selected files.")
