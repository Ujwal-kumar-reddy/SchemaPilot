from dataclasses import dataclass
from uuid import UUID

import sqlglot

from ..ingestion.validation import reject
from .orm import extract_models, resolve_relationships
from .schema import SchemaDocument, Source, note
from .sql_extract import apply_sql
from .sql_parser import StatementLimit, parse_sql

VERSION = f"postgres-static-1/sqlglot-{sqlglot.__version__}"
MAX_FILE_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_TABLES = 150
MAX_OBJECTS = 2500
MAX_DIAGNOSTICS = 5000
SOURCE_KINDS = ("sql", "sqlalchemy")


@dataclass(frozen=True, slots=True)
class InputFile:
    id: UUID
    path: str
    kind: str
    content: bytes


def check_complexity(document):
    objects = sum(
        len(table.columns) + len(table.constraints) + len(table.indexes) + len(table.orm_relationships)
        for table in document.tables.values()
    ) + len(document.namespaces)
    if len(document.tables) > MAX_TABLES or objects > MAX_OBJECTS or len(document.diagnostics) > MAX_DIAGNOSTICS:
        reject("schema_limit", "The extracted schema exceeds the object or diagnostic limit. Select fewer files.", 413)


def extract_schema(files: list[InputFile]) -> SchemaDocument:
    document = SchemaDocument()
    budget = [0]
    for file in files:
        source = Source(file_id=file.id, path=file.path, language="sql" if file.kind == "sql" else "orm", line=1)
        try:
            content = file.content.decode("utf-8-sig")
        except UnicodeError:
            note(document, source, "invalid_encoding", "The source file is not valid UTF-8.", "error")
            continue
        if file.kind == "sql":
            try:
                for statement in parse_sql(content, source, document, budget):
                    try:
                        apply_sql(document, statement)
                    except (RecursionError, ValueError):
                        note(document, statement.source, "unsupported_sql", "This statement could not be normalized within engine limits.")
                    check_complexity(document)
            except StatementLimit:
                reject("statement_limit", "The selection exceeds 1,000 SQL statements.", 413)
        else:
            extract_models(document, content, source)
            check_complexity(document)
    resolve_relationships(document)
    check_complexity(document)
    return document
