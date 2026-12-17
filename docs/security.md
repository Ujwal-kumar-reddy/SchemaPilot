# Security boundaries

| Area | Controls | Residual conditions |
| --- | --- | --- |
| Authentication | Argon2id passwords, digested opaque session IDs, revocation, bounded expiry, host-only secure HTTP-only cookies in production and database-backed rate limits. | Require exact same-origin HTTPS and one trusted edge. Audit peer attribution when adding a proxy. |
| API and tenancy | Owner-scoped data and exports, strict request models, same-origin writes, bounded input, private report caching and allowlisted production Host. | Load-test resource budgets and monitor abuse. The app does not provide an enterprise identity or policy layer. |
| PostgreSQL | Parameterized data queries, separate migration and runtime identities in the deployment guide, verified TLS and schema-head readiness. | Back up regularly, rehearse recovery, and review deploy migrations before release. |
| Ingestion | Bounded archive reads, path and secret-name checks, type filtering and per-user quotas. Static parsing and isolated DDL provide independent boundaries. | Static extraction can be partial. Treat all files and identifiers as untrusted. |
| GitHub App | Expiring, session-bound encrypted grants; one-time OAuth state and verifier; allowed repositories checked before reading. | Set repository Contents to read-only. Rehearse revoked access against a controlled installation. |
| Groq and retrieval | Explicit consent, minimized structure, local public-document retrieval and evidence ID validation. | Confirm provider credentials live. Review suggestions and derived implications as advisory. |
| Migration sandbox | Dedicated role and cluster, allowlisted recompiled DDL, resource and timeout bounds, catalog verification and cleanup. | Use Docker network and resource checks on the actual execution host. Keep customer data and applications out of the sandbox. |
| Build and secrets | Local/production environments separated, development artifacts excluded from images, tracking tools scan installed packages. Production logs avoid raw paths and user-supplied inputs. | Refresh scanned images and packages before releasing, and protect database backups and environments. |

Phase 10 is an engineering review and regression exercise. Independent security testing, OS-image lifecycle monitoring and deployment-specific checks are still needed before a production release.
