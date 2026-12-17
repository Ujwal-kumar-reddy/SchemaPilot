# Architecture

SchemaPilot is a monorepo with a React and TypeScript web client, a versioned FastAPI service, and a PostgreSQL metadata store. Phase 1 establishes the process boundaries and health contract. Vite proxies API requests in development. Nginx serves the production bundle and proxies the same path in Compose. Both layouts keep browser requests same-origin.

The long-term product brief uses the tagline “Understand database changes. Detect risks. Predict failures. Deploy safely.” The initial ML objective is scenario-based risk classification. Failure prediction would require representative, independently labeled production outcomes.

```mermaid
flowchart LR
    Browser --> Edge["Vite dev proxy or Nginx"]
    Edge --> API["FastAPI /api/v1"]
    API --> DB[("PostgreSQL metadata")]
    API --> Analysis["Schema, diff, dependency graph and rules"]
    API -. "Later phases" .-> Jobs["Background jobs"]
    Analysis --> Model["Opt-in experimental classifier"]
    Analysis --> Investigation["Consented evidence investigation"]
    Investigation --> Docs["Local public documentation vectors"]
    Investigation -. "anonymized evidence" .-> Groq["Groq"]
```

## Responsibilities

| Boundary | Ownership |
| --- | --- |
| Frontend | Navigation, accessible design primitives, display of versioned API responses |
| API and schemas | HTTP contracts, input validation, error mapping and identity checks |
| Services | Repository ownership, ingestion lifecycle, jobs and result persistence |
| Analysis | Dialect-aware snapshot extraction, normalized structure, diff, dependency graph and deterministic rules |
| ML | Dataset and feature contracts, reproducible training, evaluation, artifact packaging and inference |
| AI | Provider abstraction, consent checks, evidence references and validated structured responses |
| Validation | Human-reviewed drafts and isolated, disposable environments |

The API constructs its SQLAlchemy engine once per application lifespan. Liveness is process-only. Readiness runs a fixed database probe with bounded connection and query time. PostgreSQL holds application metadata and will never serve as a validation target for customer migrations.

Compose waits for the database health check before starting FastAPI. [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)

Phase 2 adds registration, login, and logout behind the same-origin proxy and protects the workspace with cookie-backed sessions. Alembic owns the auth tables. [Authentication design](authentication.md) · [Migrations](migrations.md)

Phase 4 reads immutable, ordered repository files into a bounded static parser. PostgreSQL stores one normalized schema document per snapshot. Comparison and dependencies are derived by independent services, and the React Flow explorer consumes the resulting evidence. [Database intelligence](../phase-4.md)

Phase 5 consumes the normalized comparison and observed NetworkX relationships. The rule engine assembles stable findings and a maximum-severity assessment. A separate versioned extractor measures features directly from the same normalized structures. The authenticated API persists the result for an ordered snapshot pair and rules version. [Risk analysis architecture and evidence](../phase-5.md#architecture-and-evidence)

Phase 6 trains models offline and publishes a reviewed deployment-local artifact and manifest. The optional authenticated inference service consumes the saved feature vector. Evaluations and predictions have their own workspace and response schema. The Phase 5 assessment stays independently accessible. [Experimental model and endpoints](../ml/model-card.md)

Phase 7 builds a minimized evidence projection from an owned assessment and searches a local public-document vector index. After explicit consent, Groq returns schema-validated interpretations tied to known reference IDs. PostgreSQL stores validated reports under the existing assessment lifecycle. [Investigation architecture](../phase-7.md)

## Technical risks and design responses

| Risk | Design response |
| --- | --- |
| Unsupported SQL or incomplete input | Preserve dialect and source locations, surface coverage warnings and carry uncertainty into downstream results |
| Untrusted uploads | Apply byte and expansion limits, use server-generated storage identifiers, reject unsafe archive entries and inspect files without executing them |
| Cross-user access | Check repository membership on every resource lookup, including jobs, exports and artifact access |
| Retried or interrupted work | Persist job states and make result writes idempotent by source version and analysis configuration |
| Destructive operations | Keep drafts separate from validation. Use disposable databases and require explicit human approval for execution workflows |
| Unrepresentative labels | Track provenance and label agreement, group related migrations and gate model claims on held-out evidence |
| Private data disclosure | Require explicit consent per external investigation scope, minimize evidence and exclude secrets from logs |

## UI system

The production Compose example uses a TLS edge and a single browser origin. FastAPI and the static frontend are private behind the edge. PostgreSQL is provisioned separately with verified TLS, distinct migration and runtime roles, and a head-aware readiness check. The optional sandbox remains a separate cluster. [Production architecture and verification](../phase-10.md#final-architecture)

Phase 8 adds an owner-scoped migration review workspace backed by saved assessments. Its PostgreSQL editor and SQL diff work with immutable saved versions and use the shared theme and layout. The migration service compiles supported SQL for deterministic validation, and optional execution uses a separate disposable PostgreSQL instance with explicit user consent. [Phase 8 workflow and isolation](../phase-8.md)

The interface uses a neutral canvas, mint and forest accents, a compact developer navigation, and monospace for schema identifiers. Semantic tokens cover theme, surfaces, borders, text, accent and status. Shared UI includes the brand, theme control, layout and accessible service state. The homepage uses a labeled static schema example. The workspace shows the real service response and honest empty states until domain data exists. Decorative animation is omitted and transition styles honor reduced-motion preferences.
