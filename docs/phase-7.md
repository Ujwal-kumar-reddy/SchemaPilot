# Phase 7 · Evidence-grounded AI investigations

Open a saved migration risk assessment and choose **Open AI investigation**, or expand an individual finding and choose **Explain this finding**. SchemaPilot shows the Groq model, distinguishes configuration from a live connection check, and requests explicit consent for each investigation. Reports can be reopened, regenerated with a selected reason, copied as recommendations, and exported as JSON. The authenticated workspace retains the existing theme and layout system.

## Architecture

| System | Responsibility |
| --- | --- |
| Deterministic risk | Primary assessment, stable rule finding IDs and severity, comparison results, and observed dependency paths |
| Experimental ML | Optional class and uncalibrated scenario scores from the existing artifact |
| Groq investigation | Evidence-referenced prose for interpretation, potential consequences, recommendations, rollout considerations and validation steps |

The backend authorizes both snapshots through the saved assessment, recomputes its structural comparison, and reads the persisted rule evidence. Requests may use the first nine prioritized findings or one specific finding. The service includes at most 14 comparison items and eight dependency paths, with truncation disclosed when applicable. Experimental ML supplies optional supplementary scores. The absence of ML or documentation leaves the deterministic evidence available.

## Groq configuration

| Environment variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Server-side credential. Leave empty to keep external investigations off. |
| `GROQ_MODEL` | Model ID supporting Groq Chat Completions JSON Object Mode. Both key and model are required. |
| `GROQ_TIMEOUT_SECONDS` | HTTP operation timeout. Default 8 seconds. |
| `INVESTIGATION_PER_MINUTE` | Per-user investigation attempts in a one-minute window. Default 3. |
| `INVESTIGATION_EMBEDDINGS` | Local `word-hash.v1` default or `char-hash.v1`. |

Set these in the backend process or the existing Compose environment. Apply Alembic revision `0005_investigations` first. The app starts and functions with empty Groq settings. **Check connection** performs a Groq model metadata request without analysis evidence. A verified result confirms that the credential can see the requested model. Generation requires a separate successful request. [Groq API reference](https://console.groq.com/docs/api-reference) · [Groq JSON Object Mode](https://console.groq.com/docs/structured-outputs)

The provider interface exposes configuration, an explicit probe, and async structured generation. The Groq adapter uses a fixed HTTPS host with redirects disabled, a bounded response stream and 24-second provider deadline. It retries once on transient transport or server errors and short provider rate limits. A longer `Retry-After` is returned as an actionable delay. The API rejects malformed, incomplete or ungrounded results and does not create a placeholder report. [Groq rate limits](https://console.groq.com/docs/rate-limits)

## Documentation retrieval

The initial corpus covers PostgreSQL 17 table changes, constraint validation, FK dependencies and index builds, SQLAlchemy 2.0 constraint mappings, Alembic column operations and GitLab rolling deployment guidance. Source entries carry official URLs, titles, documentation versions where available, verified excerpts, extraction digests, and verification dates. [PostgreSQL ALTER TABLE](https://www.postgresql.org/docs/17/sql-altertable.html) · [PostgreSQL constraints](https://www.postgresql.org/docs/17/ddl-constraints.html) · [PostgreSQL CREATE INDEX](https://www.postgresql.org/docs/17/sql-createindex.html) · [SQLAlchemy constraints](https://docs.sqlalchemy.org/en/20/core/constraints.html) · [Alembic operations](https://alembic.sqlalchemy.org/en/latest/ops.html) · [GitLab migration guidance](https://docs.gitlab.com/development/database/avoiding_downtime_in_migrations/)

The offline ingestion command fetches only cataloged public HTTPS pages, extracts HTML text, verifies small topical quotations against the extracted page, and embeds bounded chunks. Each index chunk pairs a short verbatim excerpt with an application-authored topic summary for retrieval. The shipped JSON vector store records sparse 4096-dimensional normalized feature-hash vectors for both embedding providers. Word/bigram and character-trigram embeddings run locally with no service credentials. The API searches this small store by exact cosine similarity plus a lexical overlap gate, ranks matches across the scoped rule and schema-change queries, and returns up to five matching chunks. The model and app see only the selected excerpts. Sources older than 180 days are excluded until refreshed.

From the repository root with the backend environment active, regenerate the bundled index with:

```powershell
.\.venv\Scripts\python.exe -m app.investigation.documentation
```

If an excerpt changes upstream, the fetch fails without replacing the existing index. Review the source, revise the catalog text and the version if needed, and regenerate. Rebuild the image or restart the native backend after replacing the index. The runtime never fetches arbitrary user URLs. Retrieval can be absent or lexically miss related concepts. The report explicitly identifies missing documentation.

## Evidence and structured output

The prompt separates confirmed change records, rule findings, observed dependency paths, optional ML scores, retrieved documentation, and unavailable information. References such as `C1`, `F1`, and `D1` designate local evidence. `S1` identifies a public index record. The typed Groq response selects existing references and adds bounded prose. Each summary, possible impact, recommendation, sequence step and validation step must cite local evidence. The backend renders confirmed facts, severities, paths, and public links from its own evidence maps. Generated links, missing references, and common categorical safety or failure claims are rejected. Known findings can also produce literal read-only query templates with placeholders. SchemaPilot never executes the templates.

Schema and reference validation establishes attribution and basic structural grounding. It cannot prove semantic entailment or catch every misleading wording in generated recommendations. Static extraction cannot verify row contents, locks, or active clients. The fixed public corpus is small and its guidance may depend on PostgreSQL version and workload.

## Privacy and access control

Each request explicitly consents to the disclosure version. The server only sends aliased object and table IDs, known SQL type families, null/default presence, rule codes and severity, observed path shapes, feature counts, optional ML scores, and public excerpts. It never sends repository identifiers or names, SQL text, paths, custom type names, column names, literals, diagnostic messages, database credentials, or earlier generated reports. The projection allowlists fields rather than trying to clean arbitrary source strings. The prompt treats public quotations as untrusted data and the output validator prevents generated references from becoming authoritative evidence.

Reports inherit access from both assessment snapshots. The JSON report stores a consent version and timestamp, the generated interpretation and attached local evidence, and optional regeneration lineage. Deleting a source assessment cascades to its investigations. Only successful reports are saved. Failed attempts consume the scoped quota but leave the deterministic assessment accessible. The endpoint caps bodies at 2 KiB, concurrent investigations at three per process, and saved reports at 20 per assessment. PostgreSQL enforces atomic per-user and service-wide attempt counters across app workers. The API returns sanitized errors and does not log prompts, response bodies, or provider credentials.

## API

All paths are authenticated under `/api/v1/investigations`. POST requests also require an allowed Origin.

| Path | Method | Purpose |
| --- | --- | --- |
| `/provider` | GET | Configuration status without an outbound request |
| `/provider/check` | POST | Verify credentials and model metadata |
| `/analyses/{analysis_id}` | GET | List saved report metadata for the owned assessment |
| `/analyses/{analysis_id}` | POST | Start a consented investigation with optional finding scope |
| `/analyses/{analysis_id}/{report_id}` | GET | Retrieve the validated report |
| `/analyses/{analysis_id}/{report_id}/export` | GET | Download the validated report as JSON |

Generation requires `consent: true` and `consent_version: "investigation-disclosure.v1"`. A regeneration request adds the previous report ID and a reason of `clarity`, `validation_detail`, or `rollout_sequence`. The previous report must be in the same analysis and finding scope.

## Verification

- The ingestion command fetched the allowlisted public pages and verified all eight shipped excerpts before building both vector indexes.
- The complete backend suite passed 95 tests against isolated PostgreSQL. It includes the migration downgrade and re-upgrade, mocked Groq timeouts, authentication and rate limits, structured validation, retrieval provenance, and consent and redaction checks.
- The integration tests registered and used real database-backed accounts, uploaded SQL, extracted and compared snapshots, investigated the resulting findings, and verified persistence and ownership. The Groq HTTP transport was mocked. The tests also checked that a provider failure leaves the deterministic results unchanged.
- The frontend passed 11 unit tests, TypeScript and the production build. Playwright passed 8 preview cases with 8 live-only cases skipped. The desktop and mobile suite passed 14 cases against the real local API and PostgreSQL with 2 mock-only GitHub cases skipped. Groq browser traffic was mocked for investigation success and failure states.
- Compose configuration validation and Alembic model parity passed. Alembic reported `0005_investigations` at head on the isolated PostgreSQL instance.
- Live Groq inference remains unverified because this environment had no provider credentials configured.

Phase 10 adds an opt-in smoke procedure that uses only a fictional repository on an isolated local instance. It verifies consent, model availability and references on a live response when credentials are present. Provider failure-class tests use controlled responses. [Live verification procedure](phase-10.md#groq)

## Implementation files

- Added `backend/app/investigation/` for the provider adapter, document ingestion and index, privacy projection, typed response, storage and API. Added `backend/migrations/versions/0005_investigations.py`.
- Updated `backend/app/main.py`, `backend/app/models.py`, `backend/app/auth/rate_limit.py`, `backend/app/settings.py`, `backend/pyproject.toml`, `docker-compose.yml`, and `.env.example`.
- Added `frontend/src/pages/Investigation.tsx` and `frontend/src/services/investigation.ts`. Updated the frontend router, protected destination handling, risk workspace, findings panel and design-system stylesheet.
- Added `backend/tests/test_investigation.py`, `backend/tests/test_investigation_api.py`, and `frontend/e2e/investigation.spec.ts`. Updated the existing Alembic regression for the new table and its rollback.
