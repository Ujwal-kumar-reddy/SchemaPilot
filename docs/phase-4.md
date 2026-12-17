# Phase 4 database intelligence

Import PostgreSQL SQL or a project with SQLAlchemy models, open **Explore schema** on the imported repository, select sources in replay order, and extract a labeled snapshot. The explorer shows the extracted tables, columns, keys, indexes, diagnostics, and dependencies. **Comparison** accepts any two snapshots owned by the signed-in account, including from different imported repositories.

## SQL pipeline

SQLGlot tokenizes and parses PostgreSQL SQL. The tokenizer separates statements without splitting quoted values or comments on embedded semicolons. Each statement has a file UUID, path, statement number, and starting line. Invalid delimiters, parse failures, unsupported AST forms, and unresolved references produce diagnostics. A statement with an invalid tokenizable form can be skipped while later statements continue. A file that fails tokenization can contribute no SQL definitions.

| Supported PostgreSQL constructs | Behavior |
| --- | --- |
| `CREATE SCHEMA`, `CREATE TABLE` | Explicit tables, schema-qualified and quoted identifiers, built-in types, precision, arrays, user-defined type names, nullability, default expressions, generated columns and identity declarations |
| Column and table constraints | Primary keys, foreign keys with target columns and reference options, unique constraints and checks. Written definitions are retained without inferring automatically generated catalog names |
| `ALTER TABLE` | Add columns and supported constraints, drop columns and named constraints, rename tables and some columns, change types, defaults and nullability. It reports dependent check or index expressions that prevent a supported column rename |
| `DROP TABLE`, `DROP INDEX` | Removes known objects. For table and column drops, checks known incoming foreign keys and handles known cascading removal |
| `CREATE INDEX` | Explicitly named indexes, uniqueness, key and expression terms, access method, included columns and partial predicates |
| `ALTER INDEX` | Renames and supported `SET` storage parameters. Other index operations produce diagnostics |
| Queries, DML and comments | Recognized forms report that they are outside structural extraction |

The engine uses `public` for unqualified names. It reports unsupported search-path statements, psql commands, and transaction-control forms. It cannot simulate PostgreSQL transaction effects, extension objects, partitions, inheritance, table contents, implicit objects such as constraint backing indexes, or server-specific runtime behavior. It retains selected modifiers as text and flags unsupported semantics. Replay order matters. An `ALTER TABLE` file without its baseline table produces a diagnostic. Uploaded SQL is never run.

## Normalized representation and ORM

A versioned normalized document records namespaces, tables, columns, named or structural constraints, indexes, ORM declarations, and diagnostics. Stable object IDs hash explicit structural identities. Quoted names retain case, and unquoted PostgreSQL names fold to lowercase. PostgreSQL-specific normalization is isolated from the model and comparison so another dialect adapter can implement its own naming and extraction rules later.

Column ordinals preserve extraction order when PostgreSQL stores the document as JSONB. Source references point to the definition or the latest relevant statement that changed it. The snapshot describes the resulting supported structure.

The SQLAlchemy adapter uses Python AST analysis. It can read explicit declarative table names and schema options, common `Column` and `mapped_column` declarations, recognized types, simple `Mapped` annotations, literal keys, checks and indexes, and relationships to uniquely named selected models. Unavailable types and nullability can remain unresolved. The adapter never imports or executes the source. Dynamic types and constraints, complex mapper arguments, inherited declarations, application logic, reflected models, imperative models, code-generated names and custom naming conventions are outside this subset. ORM relationship edges are distinct from database foreign keys. Python Alembic scripts are outside this adapter.

## Snapshots and comparison

Revision `0003_schema` adds `schema_snapshots` with one JSONB document per snapshot, an owner-scoped repository foreign key with cascade deletion, a repository/time index, and a durable unique input fingerprint. The parser runs outside the write transaction. The repository is rechecked and locked before saving. Repeating an unchanged ordered selection reuses the existing snapshot and its label. The cache includes ordered file IDs, content checksums, dialect and engine version, including the SQLGlot version. An intentional change to extraction semantics requires incrementing the engine version.

Comparison matches normalized identities and compares definitions while excluding source-only changes. Findings report added, removed, or modified schema objects, with prior and current definitions and source references. Changes to a table's members also produce a table-level finding. Renames appear as removal and addition when names determine identity. Unnamed constraints can also appear as removal and addition when their identifying structure changes. Findings describe structure without assigning risk or predictions. A snapshot with extraction diagnostics may be partial.

## Dependencies and explorer

NetworkX builds a typed object graph for tables, columns, primary keys, foreign keys and indexes. A table projection runs directed traversal from referencing tables to referenced tables. It returns direct parents and children, transitive dependencies, a shortest directed path, and cycle groups including self-references. Validation flags missing targets, missing key/index columns, and unresolved foreign-key arity. The graph represents the selected definitions. It has no access to query usage, external services, triggers, or runtime dependencies.

React Flow renders real extracted table nodes and relationship edges. The workspace supports zoom, pan, node selection, per-node expansion, table search, namespace and relationship filtering, relationship highlighting, and table details with source references. Comparison findings can open the corresponding table in the before or after snapshot.

## API

All paths below are under `/api/v1/schema`. Owner scoping applies to every endpoint. Writes and comparison POST requests require the existing origin check.

| Method and path | Function |
| --- | --- |
| POST `/repositories/{repository_id}/extract` | Create or reuse a snapshot from a label and ordered `file_ids` |
| GET `/snapshots` | Owner-scoped snapshot history with optional `repository_id`, `offset`, and `limit` |
| GET `/snapshots/{snapshot_id}` | Snapshot metadata and normalized definitions |
| GET `/snapshots/{snapshot_id}/diagnostics` | Paginated SQL and ORM diagnostics |
| GET `/snapshots/{snapshot_id}/graph` | Object graph, table relationships, validation findings and cycle groups |
| GET `/snapshots/{snapshot_id}/tables/{table_id}` | One table definition with sources |
| GET `/snapshots/{snapshot_id}/traversal` | Dependencies for `origin` and optional path to `destination` |
| POST `/comparisons` | Compare `before` and `after` snapshot IDs, with `offset` and `limit` query parameters |

## Performance and run instructions

Extraction accepts up to 24 ordered sources, 512 KiB per file, 2 MiB per selection, 1,000 SQL statements, 150 tables, and 2,500 extracted members and namespaces. Diagnostics and ORM AST sizes are bounded. A repository can store up to 60 snapshots. Two extraction jobs per API process run via the worker thread pool. NetworkX finds strongly connected groups without enumerating every cycle. Findings and history are paginated. Graph and comparison results are derived on demand without separate stored copies. The explorer's fixed node layout is intended for bounded snapshots.

Run `docker compose up --build -d --wait` from the project root. Compose applies the new revision to the existing metadata volume. Use the [README](../README.md) for native setup and full regression commands. [SQLGlot parser documentation](https://sqlglot.com/sqlglot/parser) · [React Flow features](https://reactflow.dev/whats-new) · [NetworkX graph algorithms](https://networkx.org/documentation/stable/reference/algorithms/index.html)

## Verification

| Check | Result |
| --- | --- |
| Backend | 41 Pytest cases passed against Compose PostgreSQL and a disposable native PostgreSQL instance. Includes parser, ORM, comparison, graph, tenant access, migration, and earlier-phase regression tests |
| Frontend | 11 Vitest cases passed. TypeScript checks and the Vite production build passed |
| Browser regressions | Eight desktop and mobile Playwright cases passed with controlled responses. The two schema scenarios require the separate live run |
| Live Compose browser checks | Six desktop and mobile cases passed. They covered authentication, ingestion, SQL upload through snapshot creation, graph traversal and filtering, and comparison finding navigation. Generated test accounts and their uploads and snapshots were removed |
| Migration | The existing Compose volume reached `0003_schema (head)`. Alembic reported no model drift. Isolated downgrade and re-upgrade checks passed |
| Runtime | PostgreSQL and FastAPI were healthy after the rebuild. The Compose frontend matched the local production assets |

## Changed files

| Area | Created and modified |
| --- | --- |
| Engine | Added `backend/app/intelligence/{__init__,schema,sql_parser,sql_extract,orm,extract,compare,graph,snapshots,routes}.py`. Updated `backend/app/{main,models}.py` and `backend/pyproject.toml`. |
| Authentication regression | Updated `backend/app/auth/service.py` to serialize session expiry in UTC when PostgreSQL returns a timestamp in a different timezone. |
| Migration | Added `backend/migrations/versions/0003_schema.py`. Extended `backend/tests/test_migrations.py`. |
| Frontend | Added `frontend/src/services/schema.ts`, `frontend/src/pages/SchemaExplorer.tsx`, and `frontend/src/features/schema/{SchemaGraph,SchemaComparison}.tsx`. Updated the router, protected-route return handling, repository links, design styles, and frontend manifest and lockfile. |
| Tests | Added `backend/tests/{test_intelligence,test_schema_api}.py`, `frontend/src/features/schema/SchemaComparison.test.tsx`, and `frontend/e2e/schema.spec.ts`. |
| Documentation | Added this report and updated the README, architecture overview, data model, API contracts, and roadmap. |
