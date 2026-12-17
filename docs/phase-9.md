# Phase 9 reports, analytics and workspace polish

## UI audit before implementation

| Screen | Finding |
| --- | --- |
| Landing | Strong identity and responsive preview. The public page gives new users no direct path to a reproducible migration review. |
| Registration and login | Shared forms have validation and loading feedback. Preserve their field labels, keyboard order and theme behavior. |
| Dashboard | System health dominates the overview. Analysis and migration history are static empty panels even when saved records exist. |
| Repository management | Import, inventory and delete flows work. Changes should refresh dashboard totals and demo repositories need a persistent label. |
| Schema explorer | Search, filters, detail and traversal exist. The graph lacks an equivalent tabular view and regenerates its node projection on interaction. |
| Schema comparison | Preview has source and extraction evidence. It does not leave a historical record or generate a complete report beyond the current result pages. |
| Risk analysis | Detailed evidence and filters work. The JSON export is the only report format and the route gives limited orientation in the broader workflow. |
| ML evaluation | Frozen release metrics and SHAP ranking exist. Offline Phase 6.1 results and concrete error examples are absent. |
| AI investigation | Consent and provider status are already explicit. Citations need reliable keyboard focus and exports are JSON only. |
| Migration editor and diff | Highlighted SQL and versioned edits exist. Review stages need orientation, especially when the editor contains unsaved changes. |
| Sandbox validation | Static and live results are separate. The version context and remaining limits should also travel in an export. |
| Migration history | Per-draft events are useful. Workspace-level history is a permanent empty placeholder. |
| Settings | Theme and session actions exist, without a distinct destination explaining which settings are personal or deployment-controlled. |

The baseline production build had a 309,351-byte initial JavaScript entry, 207,685-byte schema explorer chunk and 455,186-byte migration editor chunk. The baseline measures raw built asset bytes.
## Workspace and design

The existing forest accent, neutral palette, Inter typography and JetBrains Mono identifiers now carry through the analytics grid, tables, report actions, staged migration review, and branded PDFs. Dashboard metrics lead to filtered records. Severity bars carry text and exact counts. The schema explorer adds a paged table and relationship alternative, keeps selected-table inspection, and shows a minimap for larger graphs. The workspace settings section exposes browser-local appearance, the signed-in identity, and the existing session action.

Migration review identifies the saved version, distinguishes static validation from sandbox execution, and marks unsaved changes as requiring a new validated version. Reports for historical versions show that version's lifecycle evidence. Existing approval and sandbox consent guards still handle execution and SQL export. Investigation citations focus their supporting evidence or documentation record.

The ML workspace reads frozen Phase 6 and Phase 6.1 files without fitting or changing models. Phase 6.1 includes 22 labeled fixtures in 20 linked groups, with original scenarios and public-guidance adaptations. It does not provide independent labels or production outcomes. The original classifier remains the only model available for experimental serving. Full archived experiment metrics, configuration, errors and attributions are included in the JSON report. Offline Phase 6.1 SHAP values were not published.

## Analytics and storage

`GET /api/v1/workspace/analytics` aggregates the signed-in user's existing records in PostgreSQL. A repository filter matches either snapshot of a comparison or assessment. Snapshot counts reflect that repository's own records. Date filters scope groups by their record creation timestamps. Severity scopes assessments and related migration and investigation activity by the presence of that finding severity. Counts include all matching records. The activity table fetches 20 rows per page.

Validation totals count current versions with a passing static result. Sandbox outcomes count the latest reported sandbox result attached to each included current version. Comparison history starts with revision `0007_reports_workspace`. It records the first completed comparison for each ordered snapshot pair, up to 300 saved pairs per target repository, and retains it while both snapshots exist. Older stateless comparisons were not backfilled.

## Reports and demo

| Report | Route under `/api/v1/reports` |
| --- | --- |
| Schema comparison | `/schema?before=…&after=…&format=…` |
| Deterministic risk | `/risk/{analysis_id}?format=…` |
| Experimental model research | `/ml?format=…` |
| Saved AI investigation | `/investigation/{analysis_id}/{report_id}?format=…` |
| Migration validation | `/migration/{draft_id}?version=…&format=…` |

Choose PDF for a dated, page-numbered review summary, JSON for the complete report or CSV for the underlying results table. CSV neutralizes spreadsheet formula prefixes in text cells. All routes reuse session and owner scoping, return private no-store responses and generate reports locally. The PDF renderer caps displayed detail on large reports. The existing migration workspace still controls downloads of the canonical forward and reviewed rollback SQL by version and approval.

To demonstrate the application, sign in, choose **Open demo project** in the workspace, and open one of the four scenarios. The action installs a separate fictional repository and five snapshots using the production extraction engine. It can be repeated for the same account without duplicating the demo. The repository is excluded from general analytics until explicitly included. It can be deleted from Repositories.

1. Open **Add a booking note** for an additive change, **Remove booked duration** for a destructive change, **Change booking dependency** for a foreign key change, or **Widen duration type** for a type conversion.
2. Open **Analyze migration risk**, then **Run risk analysis** to save the real assessment. AI investigation is optional and still requires provider setup and an explicit per-request consent.
3. Choose **Open migration review**, generate the draft, and review the rollback suggestion. Review the irreversible change notices for the destructive case.
4. Validate the saved SQL. The optional sandbox operates on empty schemas with a separate consent and the Phase 8 isolation controls. Approve a validated version to enable SQL export.

## Verification

Run the existing backend and frontend regression commands in the README. The Phase 9 live browser test requires `PLAYWRIGHT_LIVE_URL` and uses axe-core for automated WCAG A and AA checks. It exercises viewport widths of 320, 375, 768, 1024, 1440 and 1920 pixels. Set `PHASE9_CAPTURE=1` in the Playwright process to refresh the two Phase 9 screenshots using the fictional project. Run backend and browser sandbox checks sequentially if they share one local sandbox.

The isolated PostgreSQL 18 regression passed 119 backend tests, including Alembic upgrade and downgrade, cross-user access, owner-scoped analytics and exports, investigation export with a controlled provider response, and the Phase 8 sandbox and rollback checks. The existing sklearn fixture tests emitted two solver-option warnings. The frontend passed 11 unit tests and the TypeScript production build. The controlled Edge suite passed 10 tests and skipped 12 live-only cases.

The targeted Phase 9 Edge run passed 4 tests. Both live projects exercised the six specified widths with no horizontal viewport overflow on the audited routes. Axe reported no WCAG A or AA violations in the tested states. The schema-comparison PDF was downloaded from the running application, rendered and visually inspected. The Docker Compose configurations validated with and without the sandbox profile. Live Docker runtime and live Groq verification remain open.

The full live Edge regression passed 20 tests, with the two controlled private GitHub tests skipped in live mode. Desktop and mobile both ran the existing migration approval, sandbox, rollback and SQL download workflow. The backend and live browser suites ran in sequence against the dedicated test sandbox.

The final experiment-metric cross-check passed all three targeted backend tests and all four targeted browser tests. The Phase 6.1 decision tree shows the archived validation macro F1 of 0.389 and stress-holdout high-risk recall of 0.500. The frozen Phase 6 model's original holdout high-risk recall remains 0.000.

## Performance measurements

| Production JavaScript asset | Phase 8 | Phase 9 |
| --- | ---: | ---: |
| Initial entry | 309,351 bytes | 291,403 bytes |
| Schema explorer | 207,685 bytes | 211,350 bytes |
| Migration editor | 455,186 bytes | 457,084 bytes |
| Dashboard and repository route | In initial entry | 26,567-byte on-demand chunk |

The initial entry is 17,948 bytes smaller, about 5.8%. The explorer and editor chunks grew with their new UI. The graph defers search input, memoizes projections, limits offscreen rendering for larger diagrams, and skips graph data requests while the comparison is open. These are bundle and request-path observations. They do not establish a production latency or rendering-speed improvement.

Twenty warm calls to the new analytics service against nine fictional activity records on local PostgreSQL 18 took a median of 135.0 ms and a 95th percentile of 290.6 ms. This is a small local measurement of service calls, excluding browser rendering. Phase 8 had no equivalent analytics endpoint.

## Changed files

- **Backend:** New `backend/app/workspace/{analytics,demo,reports,routes,__init__}.py`, `backend/app/workspace/artifacts/{phase6-errors,phase61-results,phase61-selection}.json`, `backend/app/intelligence/history.py` and `backend/migrations/versions/0007_reports_workspace.py`. Updated `backend/app/{main,models}.py`, `backend/app/ingestion/{repositories,schemas}.py`, `backend/app/intelligence/routes.py`, `backend/app/migration/{schema,service}.py`, and `backend/pyproject.toml`.
- **Frontend additions:** `frontend/src/services/workspace.ts`, `frontend/src/components/ReportDownloads.tsx` and `frontend/src/features/workspace/{ResearchEvidence,WorkspaceAnalytics}.tsx`.
- **Frontend updates:** `frontend/src/App.tsx`, `frontend/src/styles/index.css`, `frontend/src/components/Theme.tsx`, `frontend/src/pages/{Workspace,Landing,SchemaExplorer,MigrationRisk,ModelEvaluation,Investigation,MigrationWorkspace}.tsx`, `frontend/src/features/repositories/RepositoryPanel.tsx`, `frontend/src/features/schema/{SchemaComparison,SchemaGraph}.tsx`, `frontend/src/features/migration/SqlEditor.tsx`, `frontend/src/services/{migration,ml,repositories}.ts` and `frontend/{package,package-lock}.json`.
- **Tests:** Added `backend/tests/test_phase9_workspace.py` and `frontend/e2e/phase9.spec.ts`. Updated `backend/tests/{test_migration_api,test_migrations}.py` and `frontend/e2e/{ingestion,workspace}.spec.ts`.
- **Documentation:** Updated `README.md` and `docs/roadmap.md`. Added `docs/phase-9.md` and `docs/screenshots/{phase9-dashboard-desktop,phase9-migration-mobile}.png`.

## Production readiness

Phase 10 remains gated on approval. Open work includes deployment configuration and operational runbooks, runtime Docker isolation verification on a working Docker host, a live consented Groq check when credentials are available, and independent ML labels and production outcome data. Automated accessibility checks cover the tested routes and states. A full accessibility assessment still requires assistive-technology and user testing.
