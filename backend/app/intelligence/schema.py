from datetime import datetime
from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


def identifier(*parts: str) -> str:
    return sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:32]


class Source(BaseModel):
    file_id: UUID
    path: str
    language: Literal["sql", "orm"]
    line: int
    statement: int | None = None


class Diagnostic(BaseModel):
    code: str
    level: Literal["error", "warning", "info"]
    message: str
    source: Source


class Column(BaseModel):
    id: str
    name: str
    ordinal: int
    data_type: str | None
    nullable: bool | None
    default: str | None = None
    generated: str | None = None
    properties: list[str] = Field(default_factory=list)
    source: Source


class Constraint(BaseModel):
    id: str
    kind: Literal["primary_key", "foreign_key", "unique", "check"]
    name: str | None = None
    columns: list[str] = Field(default_factory=list)
    target_id: str | None = None
    target_schema: str | None = None
    target_table: str | None = None
    target_columns: list[str] = Field(default_factory=list)
    expression: str | None = None
    options: list[str] = Field(default_factory=list)
    source: Source


class Index(BaseModel):
    id: str
    name: str
    unique: bool | None
    terms: list[str]
    columns: list[str]
    include: list[str] = Field(default_factory=list)
    method: str | None = None
    predicate: str | None = None
    options: list[str] = Field(default_factory=list)
    source: Source


class ORMRelationship(BaseModel):
    id: str
    name: str
    model: str
    target_id: str | None = None
    source: Source


class Table(BaseModel):
    id: str
    schema_name: str
    name: str
    model: str | None = None
    properties: list[str] = Field(default_factory=list)
    columns: dict[str, Column] = Field(default_factory=dict)
    constraints: dict[str, Constraint] = Field(default_factory=dict)
    indexes: dict[str, Index] = Field(default_factory=dict)
    orm_relationships: list[ORMRelationship] = Field(default_factory=list)
    source: Source


class Namespace(BaseModel):
    id: str
    name: str
    source: Source


class SchemaDocument(BaseModel):
    dialect: Literal["postgres", "mysql", "sqlite"] = "postgres"
    namespaces: dict[str, Namespace] = Field(default_factory=dict)
    tables: dict[str, Table] = Field(default_factory=dict)
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class ExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    dialect: Literal["postgres"] = "postgres"
    label: Annotated[str, Field(min_length=1, max_length=100)]
    file_ids: Annotated[list[UUID], Field(min_length=1, max_length=24)]


class SnapshotSummary(BaseModel):
    id: UUID
    repository_id: UUID
    repository_name: str
    label: str
    dialect: Literal["postgres"] = "postgres"
    engine_version: str
    created_at: datetime
    table_count: int
    diagnostic_count: int


class SnapshotDetails(SnapshotSummary):
    document: SchemaDocument


class SnapshotPage(BaseModel):
    items: list[SnapshotSummary]
    next_offset: int | None


class ExtractionResponse(BaseModel):
    snapshot: SnapshotDetails
    reused: bool


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: UUID
    after: UUID


class Finding(BaseModel):
    id: str
    change: Literal["added", "removed", "modified"]
    object_type: Literal["schema", "table", "column", "constraint", "index", "relationship"]
    name: str
    table_id: str | None
    previous: dict | None
    current: dict | None
    sources: list[Source]
    description: str


class ComparisonPage(BaseModel):
    total: int
    next_offset: int | None
    findings: list[Finding]


class GraphNode(BaseModel):
    id: str
    kind: Literal["table", "column", "primary_key", "foreign_key", "index"]
    label: str
    table_id: str
    source: Source


class GraphEdge(BaseModel):
    id: str
    kind: Literal["contains", "uses", "references", "foreign_key", "orm"]
    source: str
    target: str
    label: str = ""
    source_ref: Source | None = None


class GraphIssue(BaseModel):
    message: str
    source: Source


class DependencyGraph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    relationships: list[GraphEdge]
    cycles: list[list[str]]
    issues: list[GraphIssue]


class Traversal(BaseModel):
    parents: list[str]
    children: list[str]
    ancestors: list[str]
    descendants: list[str]
    path: list[str] | None = None


def table_id(schema: str, name: str) -> str:
    return identifier("table", schema, name)


def make_table(schema: str, name: str, source: Source) -> Table:
    return Table(id=table_id(schema, name), schema_name=schema, name=name, source=source)


def add_table(document: SchemaDocument, table: Table) -> None:
    document.tables[table.id] = table
    add_namespace(document, table.schema_name, table.source)


def add_namespace(document: SchemaDocument, name: str, source: Source) -> None:
    if name not in document.namespaces:
        document.namespaces[name] = Namespace(id=identifier("schema", name), name=name, source=source)


def note(document: SchemaDocument, source: Source, code: str, message: str, level="warning") -> None:
    document.diagnostics.append(Diagnostic(code=code, level=level, message=message, source=source))
