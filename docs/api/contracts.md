# API contracts

All application endpoints use `/api/v1`. Interactive documentation is at `/api/docs` and the schema is at `/api/openapi.json`.

## Health

| Method and path | Response |
| --- | --- |
| GET `/api/v1/health/live` | 200 `{"status":"ok"}` |
| GET `/api/v1/health/ready` | 200 `{"status":"ok","database":"ok"}` or 503 `{"status":"unavailable","database":"unavailable"}` |

Both endpoints are public and use `Cache-Control: no-store`. Readiness probes PostgreSQL and excludes connection details from its response.

## Authentication

| Method and path | Request and success response |
| --- | --- |
| POST `/api/v1/auth/register` | JSON `email` and `password`. Returns 201 with a session profile and sets a new cookie. |
| POST `/api/v1/auth/login` | JSON `email` and `password`. Returns 200 with a session profile and rotates the cookie. |
| POST `/api/v1/auth/logout` | No JSON payload. Returns 204 and clears the cookie. Repeating the call is safe. |
| GET `/api/v1/users/me` | Requires a valid session cookie. Returns 200 with the current user's session profile. |

A session profile contains `id` (UUID), `email`, and `expires_at` (UTC timestamp). The browser sends an allowed `Origin` for each auth POST. All four endpoints use `Cache-Control: no-store`. Auth errors have an HTTP status and a body containing `detail.code` and `detail.message`.

| Status | Codes |
| --- | --- |
| 401 | `invalid_credentials`, `session_required` |
| 403 | `origin_denied` |
| 409 | `email_taken` |
| 422 | `invalid_request` |
| 429 | `rate_limited`, with a `Retry-After` header in seconds |
| 503 | `service_unavailable` |

## Repository ingestion

Phase 3 adds raw uploads, repository listing and deletion, inventory, and a GitHub App connection. See the [ingestion API and security controls](../phase-3.md#api).

Phase 4 adds snapshot extraction and history, deterministic structural comparison, dependency graphs, traversals, table details, and parser diagnostics. [Schema API](../phase-4.md#api)

## Migration risk

Phase 5 uses the authenticated `/risk/analyses` family for running or retrieving a saved assessment and accessing its severity summary, versioned features, findings, and JSON export. [Risk API](../phase-5.md#api)

## Experimental ML

Phase 6 serves the release registry at `GET /api/v1/ml/models`, classifies a validated feature vector at `POST /api/v1/ml/predictions`, and classifies an owned assessment's saved vector at `GET /api/v1/ml/analyses/{id}/prediction`. All routes require a session. Inference requires opt-in deployment configuration. [Model card and API behavior](../ml/model-card.md)

## Evidence-grounded investigations

Phase 7 serves provider configuration, explicit connection verification, consented generation and retrieval, and JSON export under `/api/v1/investigations`. The original deterministic and ML APIs stay separate. [Endpoints and consent fields](../phase-7.md#api)

## Migration review

Phase 8 serves owner-scoped migration drafts, version history, deterministic validation, generated check results, consented sandbox runs and approved SQL downloads under `/api/v1/migrations`. [Endpoints and review semantics](../phase-8.md#api-and-storage)

## Proposed later contracts

Report generation adds separate analysis subresources and resource-level permissions.

Future domain endpoints use opaque IDs, cursor pagination for lists, a typed error body with a stable code and request ID, and explicit pending, running, succeeded and failed states for background jobs.
