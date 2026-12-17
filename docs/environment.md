# Environment settings

Local Compose reads `.env` when present. The production example uses `.env.production` and a separate migration login in `.env.production.migrate`. Templates contain no credentials. Inject secrets with the host or provider's secret manager and rotate them through an approved process.

| Settings | Purpose |
| --- | --- |
| `APP_ENVIRONMENT` | `development` by default. `production` requires secure HTTPS origins, a non-default database password, and PostgreSQL hostname verification, hides API docs, and logs sanitized request metadata. |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | App database connection or separate migration connection. `POSTGRES_HOST_PORT` is only for the local Compose port. |
| `POSTGRES_SSLMODE`, `POSTGRES_SSLROOTCERT` | Use `verify-full` in production. Set the provider CA path or `system` for system trust. |
| `POSTGRES_POOL_SIZE`, `POSTGRES_MAX_OVERFLOW` | Per-process pool limits, defaults 5 and 10. Budget these with the instance and worker counts. |
| `AUTH_ORIGINS`, `AUTH_COOKIE_SECURE`, `AUTH_SESSION_SECONDS`, `AUTH_RATE_WINDOW_SECONDS` | Exact same-origin browser access, secure cookie, session duration, and auth rate-window limits. The development localhost configuration supports HTTP. |
| `SCHEMAPILOT_HOST`, `SCHEMAPILOT_BIND`, `SCHEMAPILOT_HTTP_PORT`, `SCHEMAPILOT_HTTPS_PORT` | Caddy hostname and host-side bindings in the production Compose example. |
| `SCHEMAPILOT_ENV_FILE`, `SCHEMAPILOT_MIGRATION_ENV_FILE`, `FORWARDED_ALLOW_IPS` | Compose environment-file overrides and Uvicorn proxy trust. The production Compose template sets trust to the edge container only. |
| `INGEST_MAX_FILE_BYTES`, `INGEST_MAX_UPLOAD_BYTES`, `INGEST_MAX_EXPANDED_BYTES`, `INGEST_MAX_ENTRIES`, `INGEST_MAX_RATIO`, `INGEST_USER_MAX_REPOSITORIES`, `INGEST_USER_MAX_BYTES` | File, archive, decompression and owner storage limits. |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_CALLBACK_URL`, `GITHUB_TOKEN_KEY` | Optional all-or-none GitHub App user authorization, callback and encrypted grant storage. |
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_TIMEOUT_SECONDS`, `INVESTIGATION_PER_MINUTE`, `INVESTIGATION_EMBEDDINGS` | Optional server-side Groq authentication, exact model, timeout, per-user rate and local retrieval provider. An API key and model are required together in production. |
| `ML_EXPERIMENTAL_ENABLED`, `INSTALL_ML_RUNTIME` | Opt-in experimental serving and a Docker build argument for installing the frozen runtime. The standard production Compose disables both. |
| `SANDBOX_PROVISION_DSN`, `SANDBOX_EXECUTION_DSN` | Optional credentials for a separate sandbox cluster. For its local Compose profile, also supply the three distinct `SANDBOX_ADMIN_PASSWORD`, `SANDBOX_PROVISION_PASSWORD` and `SANDBOX_EXECUTION_PASSWORD` bootstrap credentials. |
| `API_PROXY_TARGET`, `PLAYWRIGHT_LIVE_URL`, `PLAYWRIGHT_CHANNEL`, `PLAYWRIGHT_ML_ENABLED`, `PLAYWRIGHT_SANDBOX_ENABLED`, `SCHEMAPILOT_TEST_POSTGRES` | Local preview and integration test settings. |
