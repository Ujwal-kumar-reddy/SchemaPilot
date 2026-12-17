# Database migrations

Alembic manages application metadata migrations under `backend/migrations/`. Revision `0001_auth` creates `users`, `sessions`, and `auth_rate_limits`. PostgreSQL owns the unique email constraint, session foreign key and supporting indexes. There was no application metadata schema in Phase 1.

The local Compose backend waits for PostgreSQL, applies `upgrade head`, and starts FastAPI only after the upgrade succeeds. It uses the existing PostgreSQL volume. For deployments with multiple API instances, run Alembic once as a separate release step before starting the API instances. The application itself never creates the tables.

## Inspect and upgrade

From the repository root with Compose running:

```powershell
docker compose exec backend alembic current
docker compose exec backend alembic heads
docker compose exec backend alembic check
```

For direct development, set the same PostgreSQL environment variables for Alembic and FastAPI:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
```

The initial revision's `downgrade base` drops authentication tables and deletes their data. Verify that path in a disposable database or isolated test schema. The PostgreSQL test suite creates a uniquely named schema, checks upgrade, model parity, downgrade and re-upgrade, then drops only that test schema. A persistent deployment needs a backup and an explicit rollback decision before any downgrade. [Alembic connection-sharing guidance](https://alembic.sqlalchemy.org/en/latest/cookbook.html#sharing-a-connection-across-one-or-more-programmatic-migration-commands)

Revision `0004_risk` creates saved assessments with dependent snapshot foreign keys. Downgrading to `0003_schema` deletes the saved assessments while preserving the snapshots. [Risk analysis storage](../phase-5.md#api)

Revision `0005_investigations` adds saved AI investigation reports. The assessment foreign key cascades deletions. Downgrading to `0004_risk` removes investigation reports and preserves deterministic assessments. [Investigation API and lifecycle](../phase-7.md#api)

Revision `0006_migration_workspace` adds migration drafts and immutable numbered SQL versions. A downgrade to `0005_investigations` removes the draft history, validation and sandbox reports. The disposable execution cluster has its own initialization and does not use application Alembic revisions. [Migration review and sandbox](../phase-8.md)

Revision `0007_reports_workspace` adds saved comparison history. Production runs `alembic upgrade head` as a one-shot release step under a separate database owner. API readiness verifies that the installed Alembic head matches the packaged migrations. [Deployment, backup and recovery](../deployment.md)
