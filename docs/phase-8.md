# Phase 8 migration workspace

From an existing deterministic risk assessment, choose **Open migration review**, then **Generate draft**. The workspace displays the selected baseline and target snapshots, generated SQL, changed objects, dependency evidence, risk findings and revision history. Edit in the PostgreSQL editor, compare with the original draft, then save a version. Generated rollback SQL stays separate until a reviewer explicitly accepts or edits it as reviewed rollback.

## Generation and validation

The planner compares normalized PostgreSQL snapshots, preserves the baseline definitions and orders foreign key removals before affected keys and tables. It creates tables and unique keys before dependent foreign keys. It stops generation when the snapshots or operations exceed the supported subset and explains the limitation. Review the inherited Phase 5 assessment alongside the draft.

| Operation | Supported subset |
| --- | --- |
| Tables and columns | Create and drop tables, add and drop columns, change nullability and supported constant defaults |
| Type changes | Bounded built-in PostgreSQL types and same-column casts using the target built-in type |
| Constraints | Primary key, unique, supported simple CHECK and foreign keys; alteration through explicit drop and add |
| Indexes | Simple named B-tree indexes on columns, including unique indexes |
| Names and scope | Bounded simple PostgreSQL identifiers in the public schema |

The closed DDL compiler recognizes the supported syntax, produces canonical SQL and rejects operations outside that grammar. Static validation replays the operations against the baseline model, checks dependencies, constraints, types and foreign key consistency, then compares the modeled result with the target. Findings can identify the rule, severity, statement, object, evidence and suggested correction. A static pass is evidence about the supported model. PostgreSQL execution is a separate report.

Renames are unavailable and cannot be inferred reliably from two snapshots. A removed and added object can represent a rename. Review destructive drop and add pairs before proceeding. Complex expressions, custom types, procedural code, DML, expression or partial indexes, and migrations requiring data backfills or phased application deployment are outside the subset. Review warnings for locks, compatibility and casts. Compatibility with deployed clients or real rows requires separate evidence.

## Review, rollback and export

A draft starts as **Generated** or **Draft** and supports **Under review**, **Validated**, **Approved by user**, **Exported** and **Rejected**. Saved edits increment the version. Static validation shows the exact canonical forward and reviewed rollback SQL. User approval applies to the validated version, and SQL downloads use the canonical reviewed text. Version history shows saved SQL and timestamped actions. Sandbox consent is a separate explicit action scoped to the current validated version and its review digest.

Automatic rollback suggestions reverse supported schema changes. Recreating a dropped table or column restores its structure only. Dropped or transformed rows may require a backup or an independently designed recovery plan. A data-losing conversion can produce a structurally valid reverse migration even when the original values are unrecoverable.

## Optional sandbox

The default install has static review enabled and sandbox execution disabled. To enable the Compose profile, use a dedicated sandbox instance and set five distinct server-side variables in the local environment. Use strong, unique URL-safe passwords in the three password fields and substitute the matching values in the two DSNs.

| Variable | Purpose |
| --- | --- |
| `SANDBOX_ADMIN_PASSWORD` | Bootstrap password for the sandbox administrator |
| `SANDBOX_PROVISION_PASSWORD` | Password for the isolated database provisioner |
| `SANDBOX_EXECUTION_PASSWORD` | Password for the restricted DDL executor |
| `SANDBOX_PROVISION_DSN` | DSN using `host=sandbox-db port=5432 dbname=schemapilot_sandbox_control user=schemapilot_sandbox_provisioner password=…` |
| `SANDBOX_EXECUTION_DSN` | DSN using `host=sandbox-db port=5432 dbname=schemapilot_sandbox_control user=schemapilot_sandbox_executor password=…` |

```powershell
docker compose --profile sandbox config --quiet
docker compose --profile sandbox up --build -d --wait
```

The PostgreSQL 17 service has a private internal network, no published port or host data mounts, ephemeral bounded storage and CPU, memory and process limits. The API checks the dedicated control marker, server address, database inventory and fixed role permissions before creating randomly named baseline and target databases. The executor owns neither database nor cluster and receives limited connection and public-schema privileges in the new databases. A cluster advisory lock serializes runs. The compiler emits only allowlisted DDL, and the worker sets PostgreSQL statement, lock and idle-transaction timeouts plus a request execution deadline. Bootstrap uses structural snapshot SQL only. Cleanup forcibly drops the disposable databases, retries on transient failures and reports unsuccessful cleanup. The sandbox uses isolated credentials and must have no production data or access. [PostgreSQL database creation](https://www.postgresql.org/docs/17/sql-createdatabase.html) · [Role privileges](https://www.postgresql.org/docs/17/sql-createrole.html) · [ALTER TABLE behavior](https://www.postgresql.org/docs/17/sql-altertable.html)

The sandbox compares PostgreSQL catalogs against a fresh target schema and optionally applies reviewed rollback SQL and compares the result against the baseline. Tests are generated from actual structural changes and cover affected relations, column types and nullability, constraints, foreign keys and indexes. They start as **Not run**. Checks only pass with live catalog evidence. Data compatibility and deployed-client compatibility remain unverified. Successful sandbox verification covers the empty schemas and PostgreSQL configuration used by that run.

## Investigation integration

The existing Phase 7 investigation can explain the saved operation categories, discuss sequencing, suggest safer review steps and propose additional checks. The same per-request consent governs provider access. The server sends bounded operation categories and validation statuses with reference IDs. SQL and local object names stay in SchemaPilot. AI suggestions appear in the advisory investigation, where Phase 7 validates the output shape and evidence references. Deterministic checks provide execution evidence and only the user can approve a version. The experimental classifier does not participate in review, execution or export decisions.

## API and storage

All endpoints are under `/api/v1/migrations`. They require a session and access to the saved risk assessment. Write operations also check the request origin. Request limits include 64 KiB per SQL script and 80 DDL statements per compiled script.

| Method and path | Purpose |
| --- | --- |
| GET `/analyses/{analysis_id}` | List drafts for a saved assessment |
| POST `/drafts` | Generate and save an initial version |
| GET `/drafts/{draft_id}?version={n}` | View the current or selected version and history |
| POST `/drafts/{draft_id}/versions` | Save forward and explicitly reviewed rollback edits |
| POST `/drafts/{draft_id}/rollback` | Regenerate the structural rollback suggestion |
| POST `/drafts/{draft_id}/review` | Update review status for the current version |
| POST `/drafts/{draft_id}/validate` | Compile, validate and generate structural checks |
| GET `/drafts/{draft_id}/tests?version={n}` | Retrieve checks and their latest available evidence |
| POST `/drafts/{draft_id}/sandbox` | Run consented sandbox verification for a validated version |
| POST `/drafts/{draft_id}/export/{forward\|rollback}` | Download approved canonical PostgreSQL SQL |

Alembic revision `0006_migration_workspace` adds `migration_drafts` and `migration_versions` to the application metadata database. Downgrading this revision removes drafts, version history and their validation and sandbox reports.

## Verification commands

```powershell
$env:SCHEMAPILOT_TEST_POSTGRES = "1"
.\.venv\Scripts\python.exe -m pytest backend
docker compose config --quiet
docker compose --profile sandbox config --quiet
cd frontend
npm test
npm run test:e2e
```

Configure the metadata database and both dedicated sandbox DSNs in the backend test environment to opt into live PostgreSQL checks. To exercise the browser workflow against the running application, set `PLAYWRIGHT_LIVE_URL` to its local frontend URL and `PLAYWRIGHT_SANDBOX_ENABLED=1`, then run `npm exec -- playwright test --workers=1`. Give backend and browser suites separate sandbox instances or run them sequentially so they do not contend for the cluster lock. Optional live ML regression checks use `PLAYWRIGHT_ML_ENABLED=1` and a backend with inference enabled. Use a disposable application database because the live browser suite registers test accounts and uploads fixtures.

The backend run passed all 116 tests using local PostgreSQL 18 test instances. It covered Alembic upgrade, downgrade and schema parity, owner-scoped APIs, SQL validation, target catalog comparison, rollback, timeout and removal of disposable databases. The frontend build and 11 unit tests passed. Compose configuration validated with and without the sandbox profile. The Docker Desktop engine was unavailable, so container runtime isolation was not exercised. Provider and private GitHub authorization checks use controlled responses and did not contact those external services.

The controlled Edge browser run passed 8 tests and skipped 10 that require a running backend. The live Edge rerun passed 16 tests across desktop and mobile, with two controlled private GitHub scenarios skipped. Both live Phase 8 runs matched the target catalog, restored the baseline with reviewed rollback, verified cleanup and downloaded the approved SQL. The first desktop attempt overlapped a backend sandbox test and correctly received a busy response. The serial rerun completed with zero disposable databases left.

## File inventory

- New backend module `backend/app/migration/` with `__init__.py`, `planner.py`, `routes.py`, `sandbox.py`, `schema.py`, `service.py`, `sql.py` and `validation.py`.
- Updated backend integration in `backend/app/main.py`, `models.py`, `settings.py` and `backend/app/investigation/{groq,schema,service}.py`.
- New Alembic revision `backend/migrations/versions/0006_migration_workspace.py`, new tests `backend/tests/test_migration_api.py` and `test_migration_workspace.py`, and updated `backend/tests/test_migrations.py`.
- New frontend files `frontend/src/pages/MigrationWorkspace.tsx`, `frontend/src/features/migration/SqlEditor.tsx`, `frontend/src/services/migration.ts` and `frontend/e2e/migration.spec.ts`.
- Updated frontend entry and integrations in `frontend/src/App.tsx`, `frontend/src/features/auth/ProtectedRoute.tsx`, `frontend/src/pages/{Investigation,MigrationRisk}.tsx`, `frontend/src/services/investigation.ts`, `frontend/src/styles/index.css`, `frontend/package.json` and `frontend/package-lock.json`.
- New `sandbox/Dockerfile` and `sandbox/init.sql`. Updated `.env.example` and `docker-compose.yml`.
- New `docs/phase-8.md`. Updated `README.md`, `docs/roadmap.md`, `docs/api/contracts.md` and `docs/architecture/{overview,data-model,migrations}.md`.
