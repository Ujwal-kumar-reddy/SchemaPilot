from uuid import uuid4

from app.intelligence.compare import compare_schemas
from app.intelligence.extract import InputFile, extract_schema
from app.intelligence.graph import build_graph, traverse
from app.intelligence.schema import table_id


def extract(text, kind="sql", filename="schema.sql"):
    return extract_schema([InputFile(uuid4(), filename, kind, text.encode())])


def test_postgres_quoted_namespace_constraints_types_and_source_locations():
    schema = extract("""-- first comment; not a statement
CREATE SCHEMA myapp;
CREATE TABLE myapp.customer (id uuid CONSTRAINT customer_pk PRIMARY KEY);
CREATE TABLE myapp."Order" (
  "Id" BIGINT GENERATED ALWAYS AS IDENTITY,
  buyer uuid NOT NULL REFERENCES myapp.customer(id) ON DELETE CASCADE,
  total numeric(12, 2) DEFAULT 0,
  labels text[],
  memo text DEFAULT 'a;b',
  CONSTRAINT unique_buyer_amount UNIQUE (buyer, total),
  CONSTRAINT valid_total CHECK (total >= 0)
);
""")
    assert not schema.diagnostics
    order = schema.tables[table_id("myapp", "Order")]
    assert order.source.line == 4 and order.source.statement == 3
    assert order.columns["Id"].generated
    assert not order.columns["Id"].nullable
    assert order.columns["total"].data_type.replace(" ", "") in {"DECIMAL(12,2)", "NUMERIC(12,2)"}
    assert order.columns["labels"].data_type == "TEXT[]"
    assert order.columns["memo"].default == "'a;b'"
    keys = {value.kind: value for value in order.constraints.values()}
    assert keys["foreign_key"].target_id == table_id("myapp", "customer")
    assert keys["foreign_key"].options == ["ON DELETE CASCADE"]
    assert keys["foreign_key"].target_columns == ["id"]
    assert keys["unique"].columns == ["buyer", "total"]
    assert keys["check"].expression == "total >= 0"
    customer = schema.tables[table_id("myapp", "customer")]
    assert not customer.columns["id"].nullable
    assert next(iter(customer.constraints.values())).name == "customer_pk"


def test_supported_alter_table_and_index_changes_replay_in_file_order():
    schema = extract("""CREATE TABLE record (id integer PRIMARY KEY, note text, spare text);
CREATE UNIQUE INDEX note_idx ON record USING btree (lower(note), id DESC) INCLUDE (spare) WHERE note IS NOT NULL;
ALTER INDEX note_idx SET (fillfactor = 80);
ALTER INDEX note_idx RENAME TO note_lookup;
ALTER TABLE record ADD COLUMN revision smallint DEFAULT 1, ALTER COLUMN note SET NOT NULL;
ALTER TABLE record ALTER COLUMN revision TYPE BIGINT;
ALTER TABLE record ALTER COLUMN revision DROP DEFAULT;
ALTER TABLE record ADD CONSTRAINT positive_rev CHECK (revision >= 0);
ALTER TABLE record DROP CONSTRAINT positive_rev;
CREATE TABLE temporary (id int);
DROP TABLE temporary;
""")
    assert not schema.diagnostics
    assert len(schema.tables) == 1
    table = schema.tables[table_id("public", "record")]
    assert table.columns["revision"].data_type == "BIGINT"
    assert table.columns["revision"].default is None
    assert not table.columns["note"].nullable
    assert all(constraint.name != "positive_rev" for constraint in table.constraints.values())
    index = table.indexes["note_lookup"]
    assert index.unique and index.method == "btree"
    assert {"note", "id", "spare"} == set(index.columns)
    assert index.include == ["spare"]
    assert "note" in index.predicate
    assert index.options == ["fillfactor = 80"]
    assert index.source.statement == 4


def test_parse_errors_and_unsupported_statements_have_traceable_diagnostics():
    schema = extract("""CREATE TABLE first_table (id int);
CREATE TABLE broken (id INT,,);
CREATE VIEW ignored AS SELECT * FROM first_table;
INSERT INTO first_table VALUES (1);
CREATE TABLE later (id int);
""")
    assert {"first_table", "later"} == {table.name for table in schema.tables.values()}
    diagnostics = {item.source.statement: item for item in schema.diagnostics}
    assert diagnostics[2].level == "error"
    assert diagnostics[2].source.line == 2
    assert diagnostics[3].code == "unsupported_sql"
    assert diagnostics[4].code == "outside_structure"
    assert all(item.source.path == "schema.sql" for item in diagnostics.values())
    broken = extract("CREATE TABLE t (val text DEFAULT 'unclosed);")
    assert broken.diagnostics[0].code == "tokenize_error"


def test_drop_cascade_and_column_rename_preserve_known_references():
    schema = extract("""CREATE TABLE p (id int PRIMARY KEY);
CREATE TABLE c (parent int REFERENCES p(id));
ALTER TABLE p RENAME COLUMN id TO key;
DROP TABLE p;
""")
    key = next(iter(schema.tables[table_id("public", "c")].constraints.values()))
    assert key.target_columns == ["key"]
    assert "key" in schema.tables[table_id("public", "p")].columns
    assert schema.diagnostics[-1].code == "dependent_object"
    cascade = extract("CREATE TABLE p (id int PRIMARY KEY); CREATE TABLE c (parent int REFERENCES p(id)); DROP TABLE p CASCADE;")
    assert len(cascade.tables) == 1
    assert not cascade.tables[table_id("public", "c")].constraints


def test_static_sqlalchemy_does_not_execute_and_distinguishes_unresolved(tmp_path):
    sentinel = tmp_path / "never-created"
    source = f"""from sqlalchemy import String, ForeignKey, UniqueConstraint, CheckConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

open({str(sentinel)!r}, 'w').write('not executed')

class Customer(Base):
    __tablename__ = "customer"
    id: Mapped[int] = mapped_column(primary_key=True)
    orders: Mapped[list["Order"]] = relationship()

class Order(Base):
    __tablename__ = "order"
    __table_args__ = (
        UniqueConstraint("name", "buyer", name="uniq_buyer"),
        CheckConstraint("name <> ''", name="valid_name"),
        Index("order_buyer", "buyer"),
        {{"schema": "sales"}},
    )
    buyer: Mapped[int] = mapped_column(ForeignKey("customer.id", ondelete="CASCADE"))
    name: Mapped[str | None] = mapped_column(String(80), server_default=text("'anonymous'"))
    unresolved = mapped_column(use_custom_type())
    model_link = relationship(compute_target())
"""
    doc = extract(source, "sqlalchemy", "models.py")
    assert not sentinel.exists()
    customer = doc.tables[table_id("public", "customer")]
    order = doc.tables[table_id("sales", "order")]
    assert customer.orm_relationships[0].target_id == order.id
    assert order.columns["name"].nullable is True
    assert order.columns["name"].data_type == "VARCHAR(80)"
    assert order.columns["name"].default == "'anonymous'"
    assert order.columns["unresolved"].data_type is None
    assert {value.kind for value in order.constraints.values()} == {"foreign_key", "unique", "check"}
    assert order.indexes["order_buyer"].columns == ["buyer"]
    assert all(item.source.statement is None for item in doc.diagnostics)
    assert any(item.code == "orm_unresolved" for item in doc.diagnostics)


def test_comparison_is_deterministic_and_ignores_source_only_changes():
    before_text = """
CREATE TABLE unchanged (id int);
CREATE TABLE ledger (id int PRIMARY KEY, status text DEFAULT 'old', removed boolean);
CREATE TABLE retired (id int);
CREATE INDEX old_idx ON ledger (removed);
"""
    before = extract(before_text)
    assert compare_schemas(before, extract("\n\n" + before_text, filename="copy.sql")) == []
    after = extract("""
CREATE TABLE unchanged (id int);
CREATE TABLE ledger (id bigint PRIMARY KEY, status text DEFAULT 'new' NOT NULL, added uuid, CONSTRAINT valid CHECK (id > 0));
CREATE TABLE new_table (id int);
CREATE UNIQUE INDEX new_idx ON ledger (added);
""", filename="after.sql")
    findings = compare_schemas(before, after)
    assert findings == compare_schemas(before, after)
    lookup = {(item.object_type, item.name): item for item in findings}
    assert lookup["table", "public.ledger"].change == "modified"
    assert lookup["table", "public.retired"].change == "removed"
    assert lookup["table", "public.new_table"].change == "added"
    assert lookup["column", "public.ledger.removed"].change == "removed"
    assert lookup["column", "public.ledger.added"].change == "added"
    changed = lookup["column", "public.ledger.status"]
    assert changed.previous["default"] == "'old'"
    assert changed.current["default"] == "'new'"
    assert changed.current["nullable"] is False
    assert [item.path for item in changed.sources] == ["schema.sql", "after.sql"]
    assert lookup["index", "public.ledger.old_idx"].change == "removed"
    assert lookup["index", "public.ledger.new_idx"].current["unique"] is True
    assert lookup["constraint", "public.ledger.valid"].change == "added"


def test_networkx_graph_uses_resolved_fk_paths_and_reports_cycles_and_missing_targets():
    doc = extract("""CREATE TABLE a (id int PRIMARY KEY, b_id int REFERENCES b(id));
CREATE TABLE b (id int PRIMARY KEY, a_id int REFERENCES a(id));
CREATE TABLE c (id int PRIMARY KEY, a_id int REFERENCES a, missing_id int REFERENCES missing(id));
CREATE INDEX c_index ON c (a_id);
CREATE TABLE solo (id int PRIMARY KEY, p int REFERENCES solo(id));
""")
    a, b, c, solo = (table_id("public", item) for item in ("a", "b", "c", "solo"))
    graph, _ = build_graph(doc)
    assert {tuple(sorted(group)) for group in graph.cycles} == {tuple(sorted((a, b))), (solo,)}
    assert {node.kind for node in graph.nodes} == {"table", "column", "index", "primary_key", "foreign_key"}
    assert any("missing" in issue.message for issue in graph.issues)
    assert len(graph.relationships) == 4
    path = traverse(doc, c, b)
    assert path.parents == [a] and path.path == [c, a, b]
    assert sorted(traverse(doc, a).children) == sorted([b, c])
    assert traverse(doc, a, c).path is None
