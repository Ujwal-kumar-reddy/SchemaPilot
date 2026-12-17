# Phase 5 · Deterministic migration risk analysis

Sign in and open **Migration Risk Analysis** from the workspace, or select **Analyze migration risk** in an existing schema comparison. Choose two PostgreSQL snapshots in baseline → proposed order. A saved assessment includes filterable findings, evidence, affected objects, mitigations, and an exportable JSON report. Findings link to table details on the side where the evidence exists.

## Architecture and evidence

`backend/app/risk/changes.py` derives typed changes from the Phase 4 comparison. `dependencies.py` reuses the NetworkX dependency graph. `rules.py` defines rule IDs, evidence predicates, categories, severities, explanations, and mitigations. `engine.py` assembles stable finding IDs and a summary. `features.py` exposes the reproducible structural feature extractor.

Each finding carries its object identity and side, stable comparison IDs, before and after definitions, and source paths and line numbers where available. **Observed** marks a directly supported structural change. **Conditional** marks an inferred consequence or incomplete evidence. The engine uses static snapshot declarations and leaves imported files untouched.

Foreign-key paths run from the dependent table to the referenced table within one snapshot. Column-specific analysis requires an exact referenced-column match at the nearest hop. A path can extend through further observed relationships and retains their IDs, referencing columns and source references. Only resolved static ORM declarations contribute ORM evidence. The summary includes coverage diagnostics and unresolved graph relationships. Inline evidence caps each finding at 24 paths and 24 related objects with omission counts. Whole-table changes suppress redundant child rules. A uniquely matched index or constraint with equivalent structure suppresses removal warnings on a name-only change.

## Severity and aggregation

| Severity | Meaning |
| --- | --- |
| Critical | Observed whole-table removal with potential loss of the stored dataset |
| High | Material integrity, data compatibility or existing-client concern |
| Medium | An invariant, application dependency or operational effect merits review |
| Low | Targeted follow-up for a narrower issue supported by the available structure |
| Informational | A recognized compatible widening or a limitation requiring interpretation |

The overall **rule-based assessment** is the highest emitted severity. With zero findings it reads **No rules triggered**. Severity ranks review priority. The summary also reports counts per severity, distinct affected tables, constraints and indexes, critical finding IDs and distinct mitigations.

## Rule definitions

| Rule ID | Trigger and principal evidence |
| --- | --- |
| `DROP_TABLE` | The baseline table identity is absent from the proposed schema. Critical |
| `DROP_COLUMN` | A baseline column identity is absent on a retained table. High |
| `DROP_CONSTRAINT` | A check constraint disappears from a retained table. Medium |
| `DROP_FOREIGN_KEY` | A foreign key disappears from a retained table. High |
| `DROP_INDEX` | An explicit index disappears from a retained table. Medium |
| `COLUMN_TYPE_CHANGED` | Two known normalized type declarations differ. Medium or informational for recognized text widening |
| `LOSSY_TYPE_CONVERSION` | The two types meet a supported integer, length, precision, scale or timestamp narrowing predicate. High |
| `COLUMN_TYPE_UNRESOLVED` | A modified column has a type on one side only. Informational |
| `TIGHTEN_NULLABILITY` | Explicit nullable → required transition. High |
| `REMOVE_DEFAULT` | Prior default disappears without a generated replacement. Medium |
| `ADD_REQUIRED_COLUMN` | A retained table gains a required column without default or generated value. High |
| `PRIMARY_KEY_CHANGED` | A primary key changes on a retained table. High |
| `UNIQUE_CONSTRAINT_CHANGED` | A unique constraint changes on a retained table. Medium |
| `FOREIGN_KEY_CHANGED` | A retained table gains or modifies an FK. High |
| `REFERENCED_COLUMN_CHANGED` | Removal or known type change matches the exact referenced column of a baseline FK. High |
| `NEW_DEPENDENCY_VIOLATION` | A new or surviving FK conflicts with a changed local column, known target or key. High with complete coverage, medium with incomplete coverage |
| `CONSTRAINT_VALIDATION_COST` | A supported enforcing constraint is added or changed on an existing table. Medium |
| `POSSIBLE_TABLE_REWRITE` | A supported non-binary transition or an added column with identity, stored generation or recognized volatile default may require physical work. Medium |
| `FK_WITHOUT_OBSERVED_INDEX` | A changed FK lacks simple covering leading keys, or previously observed coverage disappears. Requires complete coverage. Low |
| `DOWNSTREAM_DEPENDENCY_IMPACT` | A relevant destructive or compatibility change has an observed inbound FK path. Medium |
| `ORM_RELATIONSHIP_IMPACT` | A surviving model has a resolved baseline ORM declaration pointing to a removed table. Medium |
| `ORM_MAPPING_CHANGED` | A resolved baseline ORM declaration changes or disappears on a retained table. Low |

PostgreSQL validates certain new constraints and can rewrite tables for some added columns or type transitions. The concrete cost depends on the actual DDL and data. Foreign keys can benefit from indexing the referencing columns, and PostgreSQL leaves the creation of these indexes to the developer. [PostgreSQL 17 ALTER TABLE](https://www.postgresql.org/docs/17/sql-altertable.html) · [PostgreSQL 17 constraints](https://www.postgresql.org/docs/17/ddl-constraints.html)

## Feature schema

`app.risk.features.extract_features(before, after)` accepts two normalized `SchemaDocument` values and returns a Pydantic `FeatureVector`. `schema_version` is the literal `migration-features.v1`. Count fields are strict integers from 0 to 100,000. The two indicators accept only integer 0 or 1. The schema rejects missing or extra keys and coercion from floats, strings, and booleans. Zero represents no measured evidence. The unresolved comparison counters record unknowns separately.

| Field | Definition |
| --- | --- |
| `affected_tables` | Distinct tables with an observed structural change |
| `removed_columns`, `added_columns` | Column changes by identity, including columns on removed or added tables |
| `modified_columns` | Retained columns with changed definitions |
| `removed_indexes` | Removed explicit index identities, including indexes on removed tables |
| `modified_constraints` | Paired constraint identities with changed definitions, including unambiguous unnamed FK replacements |
| `affected_foreign_keys` | Distinct FK identities changed or observed along affected dependency paths, including FKs declared on added or removed tables |
| `dependent_objects` | Distinct dependent object IDs on observed impact paths |
| `destructive_operations` | Removed table, column, constraint or index diff entries, with no separate child removals for a removed table |
| `known_type_changes` | Modified columns with different known canonical type declarations |
| `unresolved_type_comparisons` | Modified columns with a missing declared type on either side |
| `tightened_nullability` | Explicit nullable → required transitions |
| `unresolved_nullability_comparisons` | Modified columns lacking nullability on either side |
| `removed_defaults` | Modified columns losing their default without a generated replacement |
| `required_columns_added` | Added required columns without default or generation on retained tables |
| `contains_type_conversion` | 1 when a known type changes, otherwise 0 |
| `contains_nullability_change` | 1 when a retained column changes explicitly known nullability, otherwise 0 |
| `backward_compatibility_signals` | Unique diff entries for table or column removal, known type change, tighter nullability, default removal or required addition |
| `structural_operations` | Count of structural diff entries with table containers counted only for changes to their own definitions |
| `dependency_hops` | Distinct relationship IDs on represented paths |

The same extractor backs persisted vectors, the feature endpoint and JSON exports. Preserve the version and field names when consuming them. They use pre-deployment structural inputs only, with no severity, labels, business outcomes, or deployment telemetry. Features count differences in available modeled structure even when uncertain table-removal findings are withheld.

## API

All endpoints use `/api/v1/risk`, require a valid session, and authorize both source snapshots through their repositories. A user may compare snapshots across repositories they own. The POST also requires an allowed Origin. Ownership failures use 404.

| Method and path | Purpose |
| --- | --- |
| POST `/analyses` | JSON body `{"before":"<UUID>","after":"<UUID>"}`. Runs or reuses an assessment and returns 200 |
| GET `/analyses` | Paginated saved assessments |
| GET `/analyses/{id}` | Saved overview, summary, and feature vector |
| GET `/analyses/{id}/summary` | Severity counts, coverage, affected objects, and mitigations |
| GET `/analyses/{id}/features` | Validated versioned feature vector |
| GET `/analyses/{id}/findings` | Paginated findings with optional `severity`, `category` and case-insensitive `search` |
| GET `/analyses/{id}/findings/{finding_id}` | One finding with full stored evidence |
| GET `/analyses/{id}/export` | JSON attachment with format `schemapilot.migration-risk.v1`, analysis metadata, and all stored findings |

Lists accept `offset` and `limit` and return `next_offset` when more results exist. The assessment is keyed by ordered snapshot IDs and rules version. Limits are 80 saved assessments per proposed-version repository, 12 MiB per report, and two concurrent computations per API process. Deleting either snapshot or its repository removes the assessment. Compose applies revision `0004_risk` automatically. Rolling back to `0003_schema` removes saved risk assessments while preserving the Phase 4 snapshot table.

## Limitations

- Results depend on the normalized coverage of the imported files. Unsupported SQL, dynamic ORM code and missing inputs can hide changes or dependencies. When the proposed snapshot has no modeled tables and extraction reports warnings or errors, the engine withholds table-removal rules.
- A table or column rename without explicit lineage can resemble removal and addition. Definition equivalence handles only uniquely paired constraints and indexes on retained tables.
- Two snapshots provide structure without migration ordering, live rows, query plans, execution cost, or awareness of deployed application versions. Missing-index detection is limited to observed simple full indexes and declared keys. Loss and rewrite checks cover specific PostgreSQL patterns.
- The workspace exports JSON. Phase 5 runs synchronously and keeps reports in PostgreSQL for the existing snapshot lifecycle.

## Testing

See [README test commands](../README.md#test) for backend, frontend, production build, and desktop and mobile runs. The live Phase 5 browser spec covers comparison navigation, analysis, filtering, evidence, export, reload, affected-table navigation, dark mode and a 320 px viewport.

| Check | Result |
| --- | --- |
| Backend with PostgreSQL 17 | 71 passed. Covers the rules, feature validation, access controls, and isolated Alembic upgrade, downgrade, and re-upgrade. |
| Frontend unit tests | 11 passed across 3 files. |
| TypeScript and Vite production build | Passed. |
| Playwright desktop and mobile, preview | 8 passed, 4 live-only schema and risk cases skipped. |
| Playwright desktop and mobile, Compose | 10 passed, 2 mock-only GitHub cases skipped. Schema and risk passed on both viewport profiles. |
| Compose and Alembic | API and PostgreSQL readiness passed. `0004_risk` is head and `alembic check` found no pending operations. |

## File inventory

| Area | Created | Modified |
| --- | --- | --- |
| Backend | `backend/app/risk/{__init__,analyses,changes,dependencies,engine,features,routes,rules,schema}.py`, `backend/migrations/versions/0004_risk.py` | `backend/app/main.py`, `backend/app/models.py` |
| Frontend | `frontend/src/features/risk/AssessmentPanel.tsx`, `frontend/src/pages/MigrationRisk.tsx`, `frontend/src/services/risk.ts` | `frontend/src/App.tsx`, `frontend/src/features/auth/ProtectedRoute.tsx`, `frontend/src/features/schema/SchemaComparison.tsx`, `frontend/src/pages/SchemaExplorer.tsx`, `frontend/src/pages/Workspace.tsx`, `frontend/src/styles/index.css` |
| Tests | `backend/tests/test_risk.py`, `backend/tests/test_risk_api.py`, `frontend/e2e/risk.spec.ts` | `backend/tests/test_migrations.py`, `frontend/src/features/schema/SchemaComparison.test.tsx` |
| Docs | `docs/phase-5.md` | `README.md`, `docs/api/contracts.md`, `docs/architecture/data-model.md`, `docs/architecture/migrations.md`, `docs/architecture/overview.md`, `docs/roadmap.md` |
