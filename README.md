# SchemaPilot

For the single-service Render Blueprint, see the [Render deployment handoff](docs/render.md).

SchemaPilot is a database migration intelligence platform. Its review workflow is designed to bring schema comparison, dependency analysis and migration risk evidence together before deployment.

Phases 0–10 cover the workspace, authentication, ingestion, PostgreSQL schema intelligence, deterministic risk analysis, experimental ML, optional AI investigations, versioned migration review, analytics, downloadable reports, and production deployment preparation.

[Desktop landing](docs/screenshots/landing.png) · [Desktop login](docs/screenshots/login-desktop.png) · [Mobile registration](docs/screenshots/register-mobile-dark.png) · [Repository ingestion](docs/screenshots/ingestion-desktop.png)

## Run with Docker

Use Docker Desktop or Docker Engine with the Compose plugin. From the repository root on first setup:

```powershell
Copy-Item .env.example .env
docker compose up --build -d --wait
```

For an existing installation, keep your current `.env` and rerun the Compose command. The backend applies pending Alembic revisions to the existing PostgreSQL volume before starting. Open the [landing page](http://127.0.0.1:8080), [registration](http://127.0.0.1:8080/register), [workspace](http://127.0.0.1:8080/workspace), or [API documentation](http://127.0.0.1:8080/api/docs).

Stop the services with `docker compose down`. The PostgreSQL volume persists across restarts. The Compose ports bind to loopback.

## Demonstrate SchemaPilot

Sign in and choose **Open demo project** in the workspace. The fictional studio bookings repository provides additive, destructive, foreign key and type-conversion changes. Open a scenario to compare snapshots with the real extraction and comparison engines. Run a risk assessment, generate a draft, then review, validate and export it. The additive scenario includes a structural rollback suggestion. Sandbox execution requires its own configuration and approval. Dashboard analytics exclude demo records by default.

Download PDF, JSON or CSV from a comparison, assessment, investigation, migration validation or model evaluation. Approved forward and rollback SQL downloads remain in the migration review workspace.

[Desktop analytics with demo records](docs/screenshots/phase9-dashboard-desktop.png) · [Mobile migration review in dark mode](docs/screenshots/phase9-migration-mobile.png)

## Run services locally

Use Python 3.12, Node.js 22 LTS from 22.12 onward, and PostgreSQL. [Vite 7 requirements](https://v7.vite.dev/guide/)

These commands use the Compose database on host port 55432. For a different PostgreSQL instance, set `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` in the backend terminal.

```powershell
docker compose up -d --wait db
$env:POSTGRES_PORT = "55432"
$env:AUTH_COOKIE_SECURE = "false"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "./backend[test]"
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --no-proxy-headers --reload --reload-dir backend/app
```

From a second terminal at the repository root:

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [the Vite app](http://127.0.0.1:5173). Vite proxies `/api` to port 8000 by default. Set `API_PROXY_TARGET` in the frontend process for a different API address. Compose reads the root `.env` file. Native API and Alembic commands read process environment variables. Export the matching values if you change the example database settings.

## Test

From the repository root, with a local PostgreSQL server available and the backend test dependencies installed:

```powershell
$env:SCHEMAPILOT_TEST_POSTGRES = "1"
$env:POSTGRES_PORT = "55432"
.\.venv\Scripts\python.exe -m pytest backend
docker compose config --quiet
```

The PostgreSQL tests require permission to create and drop their temporary schemas. The flag opts into those tests. The core tests can also run without PostgreSQL and report skipped integration checks.

For the complete live browser workflow, run an isolated development deployment with the sandbox configured. Set `PLAYWRIGHT_LIVE_URL` to the local frontend, `PLAYWRIGHT_SANDBOX_ENABLED=1`, and `PLAYWRIGHT_ML_ENABLED=1` when the frozen inference runtime is enabled. Run the backend and browser suites sequentially when they share a sandbox.

```powershell
cd frontend
npm exec -- playwright test --workers=1
```

The live suite uses fictional schemas and accounts. Production-mode deployment instructions, backup and restore procedures, and environment variables are in the [deployment runbook](docs/deployment.md) and [environment reference](docs/environment.md). The standard production setup keeps inference off and API documentation private.

From `frontend/` after installing dependencies:

```powershell
npm test
npx playwright install chromium
npm run test:e2e
```

The browser suite builds the frontend and tests desktop and mobile behavior against controlled HTTP responses. For installed Microsoft Edge, set `$env:PLAYWRIGHT_CHANNEL = "msedge"` and skip the Chromium install. For live auth and upload tests against a disposable Compose stack, set `$env:PLAYWRIGHT_LIVE_URL = "http://127.0.0.1:8080"` and run the following. Each live test registers a uniquely named test account.

```powershell
npm exec -- playwright test e2e/auth.spec.ts e2e/ingestion.spec.ts --grep 'registers, restores|uploads SQL'
```

With the same live Compose URL, run `npm exec -- playwright test e2e/schema.spec.ts e2e/risk.spec.ts` for SQL upload, extraction, graph interaction, comparison, and risk review on desktop and mobile. Use a disposable local database for live browser checks.

### Experimental classifier

The model evaluation workspace shows the packaged research metrics. To serve experimental classifications explicitly, set `ML_EXPERIMENTAL_ENABLED=true` in the Compose environment and recreate the backend. Native inference requires the `.[ml-runtime]` backend extra. For local desktop and mobile verification, set `PLAYWRIGHT_ML_ENABLED=1` alongside `PLAYWRIGHT_LIVE_URL` and run `npm exec -- playwright test e2e/ml.spec.ts` from `frontend/`.

See the [training methodology](docs/ml/training-methodology.md) for the offline dependency extra and replay commands. The experimental classifier learned from authored scenarios, with no independent production validation.

### Evidence-grounded investigations

Set `GROQ_API_KEY` and `GROQ_MODEL` in the backend environment to enable optional investigations. Each request needs explicit consent to share anonymized structural evidence and public documentation with Groq. The deterministic assessment remains the primary review mechanism. The local documentation index and existing phases work without Groq. [Phase 7 setup and privacy](docs/phase-7.md)

## Architecture and milestones

- [Architecture and UI design](docs/architecture/overview.md)
- [PostgreSQL data model](docs/architecture/data-model.md)
- [Auth design and environment variables](docs/architecture/authentication.md)
- [Database migrations and rollback](docs/architecture/migrations.md)
- [Versioned API contracts](docs/api/contracts.md)
- [ML data and evaluation strategy](docs/ml/data-strategy.md)
- [Implementation roadmap](docs/roadmap.md)
- [Phase 0 and 1 implementation report](docs/phase-0-1.md)
- [Phase 2 implementation report](docs/phase-2.md)
- [Phase 3 ingestion, GitHub App setup, and implementation report](docs/phase-3.md)
- [Phase 4 database intelligence and implementation report](docs/phase-4.md)
- [Phase 5 rules, features, API and implementation report](docs/phase-5.md)
- [Phase 6 model card and inference API](docs/ml/model-card.md)
- [Phase 6 synthetic evaluation and limitations](docs/ml/evaluation-report.md)
- [Phase 6 implementation and verification report](docs/phase-6.md)
- [Phase 6.1 reliability audit, stress evaluation and experiment results](docs/phase-6.1.md)
- [Phase 7 investigation architecture and verification](docs/phase-7.md)
- [Phase 8 migration review, sandbox setup and verification](docs/phase-8.md)
- [Phase 9 design audit, demo, analytics and reports](docs/phase-9.md)
- [Phase 10 production readiness and final verification](docs/phase-10.md)
- [Security boundaries](docs/security.md)
- [Manual accessibility plan](docs/accessibility.md)
