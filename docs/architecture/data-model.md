# PostgreSQL design

Phase 1 provisioned PostgreSQL and configured connectivity. Phase 2 adds `0001_auth` for identity and sessions. Phase 3 adds `0002_ingestion` for repository metadata, file inventory and session-scoped GitHub grants. Phase 4 adds `0003_schema` for snapshots. Phase 5 adds `0004_risk` for stored assessments. Subsequent domain tables arrive with their owning phases.

| Entity | Purpose and key relationships |
| --- | --- |
| users | UUID primary key, normalized unique email, password hash, timestamps |
| sessions | User FK with cascading delete, token digest primary key, expiry and user indexes. Revocation deletes the row |
| auth_rate_limits | Scope digest primary key, request count, and indexed window expiry |
| repositories | UUID identity, owner FK, source type, file totals and optional GitHub commit metadata |
| repository_files | UUID identity, repository FK with cascaded deletion, unique normalized path per repository, size, checksum, kind and bounded PostgreSQL binary content |
| github_grants | Session digest FK with cascaded deletion, one-time state and encrypted verifier/token with expiration |
| repository_members | Composite repository and user key with role for authorization |
| source_artifacts | Repository FK, object-store key, SHA-256, byte length and provenance |
| schema_snapshots | Repository FK, ordered-source fingerprint, engine version, normalized JSONB and coverage diagnostics. Owner access derives from the repository. |
| risk_analyses | Two snapshot FKs with cascading deletion, unique ordered pair and engine version, proposed snapshot index, timestamp, summary metadata, and JSONB findings, summary and features |
| model_predictions | Analysis FK, artifact version, feature schema version, predicted class and typed scores |
| investigations | Assessment FK with cascading delete, finding scope, model and timestamp, and JSONB with consent version, evidence, citations, generated response and regeneration lineage |
| migration_drafts | Assessment FK with cascading deletion, current version, lifecycle status, UTC timestamps and JSONB generation plan and audit events |
| migration_versions | Composite draft FK and version key, timestamp, edited SQL, optional reviewed rollback SQL and JSONB static and sandbox reports |
| reports | Analysis FK, report format, export artifact reference and generation time |

Use UTC timestamps and foreign keys. Assessment ownership derives from both snapshots' repository owners. Cross-repository comparisons are supported when both repositories belong to the same authenticated user. Store private source material behind authorization. Version normalized JSONB payloads and keep identity, ownership and lifecycle state in relational columns.
