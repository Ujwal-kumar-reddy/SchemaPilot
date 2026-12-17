# Deployment and recovery

For Render, use the [single-web-service Blueprint and Dashboard runbook](render.md).

The production example on this page uses a managed Linux host with Docker Compose, a public Caddy HTTPS service, private Nginx and FastAPI services, and a managed PostgreSQL 17 database. The Compose example keeps the database port and API container private. The Render Blueprint has its own startup and HTTPS configuration. [Render Docker services](https://render.com/docs/docker) · [Render deployment hooks](https://render.com/docs/deploys)

## Provision the database

1. Provision PostgreSQL 17 in the same region as the application. Use a private connection or allowlist the application host. Enable encrypted provider backups and select retention and recovery targets.
2. In a new database, create a migration owner and a separate runtime login. Use your provider to set distinct credentials. Provisioning on an existing deployment requires reviewing ownership and recording a backup first.
3. Configure verified TLS using the provider's hostname, `POSTGRES_SSLMODE=verify-full` and its trusted CA. If it uses publicly trusted certificates, `POSTGRES_SSLROOTCERT=system` uses the bundled system roots. For a private CA, mount its PEM read-only in both backend and migration containers and set its container path.

For a new database, an administrator can use the following outline. Set login passwords through your secret manager or psql's interactive `\password role` command.

```sql
CREATE ROLE schemapilot_owner LOGIN NOCREATEROLE NOCREATEDB NOREPLICATION;
CREATE ROLE schemapilot_app LOGIN NOCREATEROLE NOCREATEDB NOREPLICATION;
CREATE DATABASE schemapilot OWNER schemapilot_owner;
REVOKE CONNECT, TEMP ON DATABASE schemapilot FROM PUBLIC;
GRANT CONNECT ON DATABASE schemapilot TO schemapilot_app;
```

Connect to the new database as the owner or its administrator, then set schema privileges before Alembic creates tables:

```sql
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO schemapilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE schemapilot_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO schemapilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE schemapilot_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO schemapilot_app;
```

Grant equivalent privileges on pre-existing application objects if upgrading an existing site. Keep `alembic_version` read-only for the runtime role while allowing normal DML on application tables. Application imports are stored in PostgreSQL, including bounded source bytes. Database recovery therefore covers both metadata and imported files. [PostgreSQL 17 verified TLS](https://www.postgresql.org/docs/17/libpq-ssl.html)

## Start an approved deployment

1. Copy `deploy/production.env.example` to `.env.production` and `deploy/production.migrate.env.example` to `.env.production.migrate`. Populate secrets outside version control and restrict access to both files. Set the approved hostname in `SCHEMAPILOT_HOST` and its exact HTTPS origin in `AUTH_ORIGINS`.
2. Verify that the Compose gateway subnet does not overlap existing networks. The edge's fixed address is the only trusted proxy for Uvicorn. Deploy this example with the edge directly responsible for incoming forwarding headers. A CDN or load balancer in front needs an explicit trusted-proxy configuration and verification.
3. On the approved host, direct DNS to the edge and allow public TCP 80/443. Preserve the Caddy volumes so certificates and account data survive restarts. Obtain approval before touching production DNS, hosts, existing databases or service URLs.
4. Run the migration once, then start the app and check the HTTPS health endpoints.

```sh
docker compose -f compose.production.yml --env-file .env.production config --quiet
docker compose -f compose.production.yml --env-file .env.production --profile migration build
docker compose -f compose.production.yml --env-file .env.production --profile migration run --rm migrate
docker compose -f compose.production.yml --env-file .env.production up -d --wait
curl --fail --silent https://schemapilot.example.com/api/v1/health/live
curl --fail --silent https://schemapilot.example.com/api/v1/health/ready
```

Confirm that `/api/docs` and `/api/openapi.json` return 404, static assets load, secure cookies work after refresh, and the origin allowlist rejects unexpected writes. Use a staging account with fictional data. Do not print expanded Compose configuration or container environment values. Configure your host log collector with retention and disk limits. Backend requests emit a request ID, route template, response status and duration.

The standard production image excludes the optional inference runtime dependencies, keeps the existing research artifacts, and serves deterministic analysis. The development Compose build still includes the frozen runtime for explicit experimental testing. The production Compose example does not configure a sandbox. Enable sandbox execution only on a separately provisioned and verified disposable service. It must never point at the application or a customer database.

## Backup, restore and rollback

For upgrades, retain the previous image, release revision and a tested database snapshot. Take provider backups or a PostgreSQL custom-format dump through a trusted client using a protected password file, verified TLS, and a dedicated backup identity. Store archives securely because they include users, files and investigation records.

```sh
pg_dump --format=custom --file=schemapilot.backup --dbname=schemapilot
pg_restore --exit-on-error --no-owner --no-privileges --dbname=schemapilot_restore schemapilot.backup
```

Restore into a newly provisioned, isolated database. Verify schema revision, representative repositories and snapshots, and report access with a staging account. Reapply the runtime grants. A rollback can redeploy the previous app if it supports the current database revision. If not, restore the approved backup to a new database and assess writes since the backup before switching traffic. Alembic downgrades can delete feature data. User-authored migration drafts and sandbox scripts are separate from application Alembic revisions. [PostgreSQL 17 backup and restore](https://www.postgresql.org/docs/17/backup-dump.html)

| Symptom | Check |
| --- | --- |
| Readiness 503 | Check DB hostname, CA trust, security rules and migration revision. Run `alembic current --check-heads` using the deployment migration identity. |
| Login or registration rejects requests | Check the exact HTTPS origin, secure cookie and approved host. Inspect the edge trust boundary if clients share a rate-limit bucket. |
| Certificates unavailable | Check DNS, port reachability and Caddy storage permissions. Test with a staging host before public cutover. |
| Provider or GitHub unavailable | Verify credential presence in the secret manager and follow the controlled integration procedure in the Phase 10 report. |
| Resource pressure | Check free disk, service limits and backups before starting builds. Preserve existing volumes while investigating. |
