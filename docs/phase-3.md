# Phase 3 repository ingestion

Authenticated users can import one PostgreSQL SQL file, a project ZIP, or a snapshot from an authorized GitHub App installation. The workspace displays upload progress, file processing, completed imports, and an owner-scoped inventory. Deleting an import removes its inventory and stored bytes in a PostgreSQL transaction.

[Desktop repository view](screenshots/ingestion-desktop.png) · [Mobile repository view in dark mode](screenshots/ingestion-mobile-dark.png)

## Architecture and storage

- `validation.py` checks upload headers, streams bounded raw request bodies, normalizes paths, and checks for UTF-8 text and recognizable SQL content.
- `archive.py` checks ZIP directories and entries before reading selected files through bounded in-memory streams. It never extracts paths to the filesystem.
- `inventory.py` discovers candidates using file names, extensions, and lightweight text markers. A SQL content check only establishes that a file looks like SQL. Future phases own parsing and schema extraction.
- `repositories.py` scopes listing, inventory, and deletion to the signed-in account. It serializes storage-quota checks per account. `storage.py` assigns file metadata and SHA-256 digests. UUIDs identify imports and files regardless of filename.
- `github.py` controls authorization and downloads. PostgreSQL stores session-bound encrypted grants and file content. Import failures roll back together with metadata. There are no application-managed temporary upload files.
- Alembic revision `0002_ingestion` extends the existing database with `repositories`, `repository_files`, and `github_grants`. Foreign keys cascade file deletion and remove GitHub grants on session revocation.

## API

All paths below follow `/api/v1`. They require the SchemaPilot session cookie. Authenticated writes also require an allowed browser origin.

| Method and path | Function |
| --- | --- |
| GET `/repositories` | List current user's completed imports with file counts and source metadata |
| GET `/repositories/options` | Read the SQL and ZIP upload caps |
| POST `/repositories/uploads/sql` | Raw SQL file body. Use `Content-Type: application/sql` or an accepted text MIME type |
| POST `/repositories/uploads/zip` | Raw ZIP file body. Use `Content-Type: application/zip` |
| GET `/repositories/{id}/files` | Read owner-scoped file paths, UUIDs, kinds, sizes and digests |
| DELETE `/repositories/{id}` | Delete the import and its stored files |
| GET / POST / DELETE `/github/connection` | Check availability and connection, start authorization, or delete the local grant |
| POST `/github/connection/complete` | Exchange a one-time OAuth code using the matching state and user session |
| GET `/github/repositories` | List available App-authorized repositories |
| POST `/repositories/github` | Import a selection with `repository_id` and explicit `allow_private` when applicable |

Raw uploads require `X-Upload-Name` containing a percent-encoded filename. The same content checks apply when the client sends `application/octet-stream`. Unknown and other users' repository IDs return the same HTTP 404. Ingestion errors use the existing typed error envelope.

## Discovery and security

The inventory supports `.sql`, Python files bearing SQLAlchemy or Alembic markers, recognizable database configuration names such as `alembic.ini` and `database.yml`, and schema definition files such as `schema.prisma`, `schema.dbml`, and `docs/schema.md`. Unrelated supported project files are skipped. The ZIP allowlist covers common source, text, and asset filenames and extensions. Other extensions and known executable, nested archive, and credential-file types are rejected. The archive rejects traversal, ambiguous paths, links, special entries, encryption, and out-of-policy compression. Unsafe names never become filesystem paths.

| Environment variable | Default |
| --- | --- |
| `INGEST_MAX_FILE_BYTES` | 1 MiB per SQL file or selected archive/GitHub file |
| `INGEST_MAX_UPLOAD_BYTES` | 8 MiB compressed ZIP body |
| `INGEST_MAX_EXPANDED_BYTES` | 16 MiB expanded ZIP contents or selected GitHub blobs |
| `INGEST_MAX_ENTRIES` | 500 ZIP entries including directories |
| `INGEST_MAX_RATIO` | 100:1 per ZIP entry |
| `INGEST_USER_MAX_REPOSITORIES` | 25 completed imports per account |
| `INGEST_USER_MAX_BYTES` | 100 MiB stored file content per account |

The reverse proxy allows request bodies up to 32 MiB and the backend enforces the configured limits independently. Raw body reception has a deadline and the API limits simultaneous ingestion per process. Imported bytes remain server-side. SchemaPilot never clones projects, evaluates the contents, or sends those bytes to an AI provider.

## GitHub App setup

1. Create a GitHub App with read-only **Contents** permission and the normal **Metadata** read permission. Configure expiring user access tokens. Install the App on the repositories users should be able to select.
2. Register the callback on the actual frontend origin, for example `http://127.0.0.1:8080/github/callback` for local Compose. For a non-loopback deployment, use HTTPS and add that origin to `AUTH_ORIGINS`.
3. Set `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_CALLBACK_URL`, and `GITHUB_TOKEN_KEY` in the server environment. Generate a Fernet key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and keep it in private configuration. Compose reads these variables from the local ignored `.env` file. With all four variables omitted, the workspace shows that GitHub is unavailable while uploads work.
4. Rebuild or restart the application. In the workspace, choose **Connect GitHub**, authorize the App, and select a repository. Private imports also require a separate confirmation for that selection. [GitHub App authorization](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)

The flow uses one-time state bound to the current session and PKCE with S256. Access tokens are encrypted on the server, expire locally within an hour, and are never returned to the frontend. Each import rechecks the App installation's repository access, then reads a single default-branch commit through the REST API. SchemaPilot reads only selected regular blobs at that commit. [GitHub App installation repository access](https://docs.github.com/en/rest/apps/installations#list-repositories-accessible-to-the-user-access-token) · [Git tree API](https://docs.github.com/en/rest/git/trees#get-a-tree)

## Scope and limitations

- Phase 3 imports UTF-8 text and compact archives. It has no background queue. Processing occurs within the request, and only completed imports appear in the repository list.
- Discovery is heuristic. Supported configuration and SQL text can contain embedded secrets. Filename rules do not redact file contents. Imported bytes are accessible only within the backend storage boundary. PostgreSQL's backups and WAL follow the deployment's retention policies.
- GitHub selection is capped at five installations and 300 listed repositories per installation. Imports are limited to 5,000 tree entries and up to 40 candidate blobs, with smaller configured size limits also enforced. Truncated trees, Git LFS pointers that fail content checks, and unsupported files may prevent import. There is no automatic synchronization or refresh-token flow. Disconnect removes the local grant and preserves prior imports.
- GitHub provider interactions were tested with deterministic HTTP responses. A real GitHub App installation and credentials are required for live GitHub verification.
- SQL parsing, schema extraction, migration analysis, ML training, and Groq integration belong to later phases.

## Verification and changed files

The Pytest suite uses temporary PostgreSQL schemas and includes the Phase 0–2 regression coverage. The browser suite uses controlled HTTP responses for GitHub and supports live local Compose tests for auth, SQL, and ZIP workflows. [Setup and test commands](../README.md)

| Verification | Result |
| --- | --- |
| Pytest against PostgreSQL | 32 passed. Covers SQL, unsafe and oversized ZIP entries, cross-account access, cleanup, GitHub PKCE and authorization boundaries, and Phase 1–2 regression |
| Vitest | 10 passed |
| TypeScript and Vite | Production build passed. The local and Compose asset fingerprints matched |
| Playwright with controlled responses | Eight desktop and mobile cases passed, including private GitHub confirmation and callback handling |
| Live Compose browser checks | Four cases passed across desktop and mobile, exercising auth, SQL and ZIP uploads, inventory and deletion. Generated test accounts and imports were removed |
| Compose migration | `0002_ingestion` is at head on the existing volume. Alembic reported no model drift and isolated downgrade and re-upgrade checks passed |
| Dependency integrity | Pip reported no broken requirements |

| Area | Changes |
| --- | --- |
| Backend | Added `backend/app/ingestion/{__init__,validation,archive,inventory,repositories,storage,github,schemas,routes}.py` and `backend/migrations/versions/0002_ingestion.py`. Updated `backend/app/{main,models,settings}.py` and `backend/pyproject.toml`. |
| Frontend | Added `frontend/src/services/repositories.ts`, `frontend/src/features/repositories/{RepositoryPanel,GitHubImport}.tsx`, and `frontend/src/pages/GitHubCallback.tsx`. Updated `frontend/src/{App.tsx,pages/Workspace.tsx,styles/index.css}`, `frontend/index.html`, and `frontend/nginx.conf`. |
| Tests | Added `backend/tests/{test_ingestion,test_github_ingestion}.py` and `frontend/e2e/ingestion.spec.ts`. Updated the migration regression, frontend app tests, and desktop/mobile auth and workspace test fixtures. |
| Operations and docs | Updated `docker-compose.yml`, `.env.example`, `README.md`, `docs/api/contracts.md`, `docs/architecture/data-model.md`, and `docs/roadmap.md`. Added this report and two repository screenshots. |
