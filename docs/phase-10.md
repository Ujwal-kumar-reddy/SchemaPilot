# Phase 10 production readiness

## Architecture and security audit

| Priority | Area | Finding and disposition |
| --- | --- | --- |
| High | Deployment | The existing Compose stack is a loopback development setup. It includes a default database password, publishes the API and database to the host, and applies Alembic on API startup. Prepare a separate HTTPS deployment with explicit credentials, private app services and a one-shot migration step. |
| High | Request logging and runtime errors | The API currently uses ordinary process access logs and framework exception handling. Production should omit raw paths, queries, cookies, credentials and error messages from operational logs, and disable interactive API documentation. |
| High | Database transport and recovery | Database connections have a bounded timeout and pool wait. Production needs verified TLS, explicit pool settings, startup readiness against the installed migration head, and a documented, tested backup-and-restore procedure. |
| High | Sandbox | Forward and rollback SQL is recompiled through an allowlist. The executor uses a limited role and a separate control marker, with a global run lock, verified target catalog and cleanup. Until actual Docker checks, the network and resource limits were configuration evidence only. |
| Medium | Authentication and API boundary | Argon2id hashes, server-side opaque session digests, revocation, exact Origin checks and per-peer/account limits are present. Production proxy trust must be narrowly scoped to preserve peer rate limits. Requests use same-origin routing and do not require CORS. |
| Medium | GitHub | GitHub App user authorization uses a session-bound one-time state, encrypted verifier and expiring encrypted tokens. Listing and imports recheck application and GitHub scope. A real installation and a controlled repository are still required to verify authorization and revocation behavior. |
| Medium | Groq and RAG | Optional inference projects minimized evidence with explicit user consent, and validates generated JSON and citations. Timeout and rate handling work through controlled tests. A live model call and credential check are independent release checks. |
| Medium | Ingestion and schema intelligence | Bounded in-memory ZIP inspection, safe entry handling, static SQL/ORM extraction and graph limits prevent code execution and restrict work per import. A process can still face aggregate memory pressure under concurrent requests. Operational limits should be verified under expected load. |
| Medium | Reporting | Reports use owner-scoped data, escape PDF markup, mitigate CSV formula interpretation and use private caching headers. Large PDF summaries are capped. Throughput and retention need deployment-specific sizing. |
| Medium | Dependencies | Scan pinned browser dependencies and resolved Python packages. The model environment freezes versions used by the approved artifact. Treat vulnerable frozen dependencies separately from the default deterministic deployment. |
| Low | Frontend and accessibility | React route chunks preserve a same-origin API, protected routes and both themes. Phase 9 exercised six widths and automated accessibility checks. Manual keyboard and screen-reader verification remain separate. |
| Low | Risk and ML | Deterministic severity and evidence stay authoritative. The classifier validates artifact hashes, versions and feature schema. Frozen and offline research results use project-authored labels with no independent production outcomes. |

## Final architecture

```mermaid
flowchart LR
    U[Authenticated browser] -->|HTTPS, same origin| E[Caddy edge]
    E -->|Frontend routes| F[Nginx and React static assets]
    E -->|API routes| A[FastAPI]
    A -->|Verified PostgreSQL TLS in production| DB[(Application PostgreSQL)]
    M[Alembic release task] -->|Separate migration login| DB
    A --> I[Static SQL extraction and dependency graph]
    I --> R[Deterministic migration risk]
    R --> V[Versioned draft and validation]
    R -.-> ML[Optional frozen experimental inference]
    R --> P[Local public documentation retrieval]
    P -.->|Consent and minimized evidence| G[Groq API]
    A -.->|Authorized read-only import| GH[GitHub App]
    V -.->|Separate explicit approval| S[(Dedicated disposable PostgreSQL)]
    V --> H[Human approval and canonical SQL export]
    DB --> B[Backups and isolated restoration]
```

The production Compose layout leaves the sandbox unconfigured. It uses the existing app and frontend containers behind a single public edge and depends on a separate PostgreSQL service. See the [deployment and recovery runbook](deployment.md), [environment settings](environment.md), [security boundaries](security.md) and [manual accessibility plan](accessibility.md).

## External integration verification

### Groq

**CONFIGURED BUT UNVERIFIED** describes the shipped integration. The verification environment did not supply a key and model and the live provider reported itself unconfigured.

1. Start an isolated local SchemaPilot deployment with a nonproduction Groq key and the exact model ID in `GROQ_API_KEY` and `GROQ_MODEL`. Store these server-side.
2. Run `python deploy/verify_groq.py --url http://127.0.0.1:8080 --consent` from an environment with the app dependencies. The script registers a temporary test account, installs the fictional studio bookings project, verifies refusal without consent, checks model availability, and requests one investigation using explicitly authorized fictional evidence. For a local TLS preview, provide its trusted CA using `--ca-file`.
3. In the generated report, inspect confirmed facts, reference IDs, retrieved citations, and missing context. Review the deployment logs for sanitized diagnostic events. The implementation uses JSON Object Mode followed by Pydantic shape and reference validation. [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
4. Use the existing controlled provider tests for timeout, malformed output, model mismatch, rate limits, bounded retries, redaction and rejected credentials. If a live bad-key check is required, use a separate test app with a deliberately invalid fixture key and issue only a connection check. Honor a real `Retry-After` if returned. [Groq error codes](https://console.groq.com/docs/errors)

### GitHub

**NOT CONFIGURED** in the verification environment. Controlled GitHub API tests cover failure and owner scoping. A live test requires a user-authorized installation.

1. Create or select a test GitHub App. Set Repository Contents to **Read-only** and allow metadata read access. Enable user authorization and expiring user access tokens. The callback is the exact approved SchemaPilot origin followed by `/github/callback`.
2. Install the app only on controlled repositories containing fictional schema files. Include one private repository with explicit owner authorization. Store the App client ID, client secret, callback URL, and a generated Fernet key in `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_CALLBACK_URL`, and `GITHUB_TOKEN_KEY`.
3. Sign into two isolated SchemaPilot accounts, connect one GitHub identity, list the installation's repositories and import a controlled repository. Confirm the private opt-in gate, bounded file inventory and owner-only results. In the other SchemaPilot account, verify the imported resource returns 404. Browser responses and logs must contain neither access tokens nor the OAuth code after callback completion.
4. Revoke the test user's GitHub App authorization or remove the test installation after permission from its owner. Repeat listing and a fresh import to verify live access is denied. Existing imported copies belong to the original SchemaPilot account and follow its retention rules. No verification step modifies a GitHub repository. [GitHub App user access tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)

## Project overview

The frontend uses React, TypeScript, Vite, Tailwind CSS, React Flow and CodeMirror. The backend uses FastAPI, Pydantic, SQLAlchemy, Alembic and PostgreSQL. SQLGlot and NetworkX support extraction and dependency analysis. ReportLab generates PDF reports. Optional inference uses the frozen scikit-learn pipeline and the separate Groq investigation integration. Docker Compose packages the services and Playwright, axe-core, Vitest and pytest verify application behavior.

[Desktop analytics with real fictional-project records](screenshots/phase9-dashboard-desktop.png) · [Mobile migration review with validated draft](screenshots/phase9-migration-mobile.png)
## Final verification and release gates

| Area | Status | Evidence or outstanding gate |
| --- | --- | --- |
| Architecture, tenancy and API controls | VERIFIED | Reviewed the existing layers and added strict production configuration, readiness checks against the Alembic head, production Host checks, request metadata logs and redacted errors. Authorization and isolation regressions passed in the native test environment. |
| Dependency advisories | VERIFIED | The initial Python scan reported advisories for cryptography 49.0.0 and pip 25.0.1. Updated to cryptography 50.0.2 and pip 26.3.1. The installed-dependency rescan checked 68 package entries and found none with advisories, and pip check found no broken requirements. npm audit reported zero known vulnerabilities for the scanned lockfile. Container OS and image inventory were outside these scans. |
| Outdated packages | PASSED WITH LIMITATIONS | npm reported updates for nine direct packages, including the React type declarations, React Flow, Vite and Vitest. Unrelated upgrades were left outside this release. Dependency pins and container base images still need a pre-deploy review. |
| Production routing and TLS | PASSED WITH LIMITATIONS | Verified a loopback Caddy 2.11.7 instance with a locally trusted CA, HTTPS redirect, real static assets, HSTS and CSP, API routing, secure register/login/logout, exact Origin enforcement and unpublished API docs. Structured server logs omitted a supplied query/header fixture. This used native processes and separate PostgreSQL TLS. Public certificates, DNS and managed hosting were not provisioned. |
| PostgreSQL upgrade and recovery | VERIFIED | In a new isolated PostgreSQL 18 database, upgrading from `0006_migration_workspace` preserved a fictional account and its stored SQL. A distinct empty database was initialized directly to head. Restored a custom-format archive into a third database and verified the imported bytes, Alembic head, parity and limited runtime role. The backend suite also covers downgrade and re-upgrade. |
| Native sandbox isolation and rollback | VERIFIED | A distinct native PostgreSQL 18 instance and restricted role ran the allowlisted script, matched the target catalog, restored the baseline with reviewed rollback, and verified cleanup. The backend checks cover consent and the execution timeout. |
| Docker runtime | FAILED | Docker Desktop started and initially returned daemon 29.5.3. The production frontend and sandbox images reached build/export steps, but Windows ran critically low on disk during backend export. The verification stack did not start. After freeing space, Desktop no longer responded to status and stop/restart commands timed out. No container health, PostgreSQL 17 runtime, volume persistence or Docker sandbox isolation was verified. No existing database volumes were removed. |
| Groq live | CONFIGURED BUT UNVERIFIED | Smoke procedure verified that the integration was installed and no key/model was configured. No inference was sent. Controlled tests cover authentication failures, timeouts, rate limits, shape validation and redaction. |
| GitHub App live | NOT CONFIGURED | Installation credentials were absent. Controlled authorization, private-access and owner-scope checks passed. Live listing and revoked-installation behavior need a real test installation. |
| RAG and evidence validation | PASSED WITH LIMITATIONS | Tested local provenance, grounded citations, consent and anonymized structure through controlled provider responses. Live Groq-supported retrieval attribution remains unverified. |
| Experimental ML | VERIFIED | Tested loading the approved artifact, the declared feature schema, model version and unavailable-artifact behavior. The original frozen model remains experimental. The Phase 6.1 decision tree remains offline and the reports are preserved. |
| Build and regression | VERIFIED | TypeScript and the production frontend build passed, with 11 Vitest checks and 129 pytest checks. The pytest run emitted two existing solver-option warnings. Controlled Edge passed 10 tests with 12 live-only cases skipped. The desktop/mobile live Edge run passed 20 tests with the two controlled GitHub cases skipped. The expanded journey verified real native sandbox execution, approval, rollback and SQL/PDF/JSON/CSV downloads in both projects. |
| Accessibility | PASSED WITH LIMITATIONS | Automated desktop/mobile axe and viewport checks ran as part of the application suite. Manual screen-reader compatibility and a full independent accessibility review remain pending. |
| Public deployment | NOT CONFIGURED | Prepared an equivalent managed-Linux and PostgreSQL deployment with local HTTPS verification. No public resources, production data or URLs were changed. |

The development, sandbox and production migration Compose definitions passed configuration validation. The final disposable-database count on the native sandbox was zero. Database recovery fixtures and the live external-integration test gates use isolated systems only.

### Finish Docker verification after the engine recovers

1. Reclaim host capacity without deleting user volumes. Finish the normal Docker Desktop stop/start cycle, then confirm `docker info`, `docker context show` and the correct Linux engine. If it remains wedged, have the host operator restart Windows under their normal maintenance procedure. Keep existing volumes intact.
2. Create a new Compose project with a unique name and loopback test ports. Set three distinct sandbox secrets in the local env file, set both sandbox DSNs, and use the example's local authorization origin. Validate Compose without printing expanded secret values.
3. Run `docker compose --profile sandbox up --build -d --wait` for that project. Check `docker compose ps`, frontend and API readiness, `postgres --version` in both database containers, and `alembic current --check-heads` plus `alembic check` in the API container.
4. With a fictional imported repository, restart the project database and check that the same account, snapshots and file inventory persist. Separately rehearse an upgrade of fixture data and restoration into a new test database. Preserve the fixture volumes until the operator approves cleanup.
5. Verify `sandbox_private` is internal using `docker network inspect`. Confirm the sandbox container is only attached to that network and has no published host port. Inspect its tmpfs, CPU, memory and PID settings and the limited executor's database role. Check that the sandbox cannot resolve or reach the application database using the named test services.
6. Run `frontend/e2e/migration.spec.ts` against the Compose frontend with `PLAYWRIGHT_SANDBOX_ENABLED=1`. Require both approval checks, an exact target catalog match, reviewed rollback, approved export and zero remaining `sp_migration_` databases. Run browser and backend sandbox tests sequentially when they share the cluster.

### Changed files

- Production hardening in `backend/app/{settings,database,main,health,operations}.py`, `backend/pyproject.toml`, `backend/Dockerfile`, `backend/.dockerignore`, `frontend/nginx.conf` and `frontend/.dockerignore`.
- New `compose.production.yml`, `deploy/{Caddyfile,production.env.example,production.migrate.env.example,verify_groq.py}`, and production tests in `backend/tests/test_production.py`. Expanded `frontend/e2e/migration.spec.ts` to exercise the connected workflow.
- Added `docs/{phase-10,deployment,environment,security,accessibility}.md`. Updated `README.md`, `docs/{roadmap,phase-7}.md`, `docs/architecture/{overview,migrations}.md`, and `docs/ml/model-card.md`.
