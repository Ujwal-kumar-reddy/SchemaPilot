# Phase 6 · Experimental machine learning

Phase 6 extends the static PostgreSQL analysis with an optional classification service and a separate evaluation workspace. The model uses the existing Phase 5 features. Its source corpus comprises 45 authored scenarios with 15 examples in each class. The release remains experimental because representative independently reviewed cases and production outcomes were unavailable, and the selected classifier missed all three high-risk cases in the synthetic holdout.

| Research area | Artifact |
| --- | --- |
| Dataset, labels and provenance | [Dataset card](ml/dataset-card.md), [versioned JSONL](ml/dataset/pg17-authored-scenarios.v1.jsonl) |
| EDA and feature parity | [Feature engineering](ml/feature-engineering.md), [EDA profile and duplicate clusters](ml/eda/profile.json) |
| Split protocol, leakage checks and tuning | [Training methodology](ml/training-methodology.md), [frozen assignments](ml/evaluation/split.json), [full experiment history](ml/evaluation/results.json) |
| Metrics, calibration and explanation | [Evaluation report](ml/evaluation-report.md), [class confusion matrices](ml/evaluation/confusion.png), [PR, ROC and reliability plots](ml/evaluation/discrimination-calibration.png) |
| False positives and false negatives | [Error analysis](ml/error-analysis.md), [individual errors and scores](ml/evaluation/errors.json) |
| Model selection and serving | [Selection](ml/model-selection.md), [model card and API](ml/model-card.md) |

## Verification

- The offline replay reproduced the split, model comparisons, SHAP results, selected model identifier, and serialized artifact digest.
- Frontend unit tests passed all 11 cases. TypeScript and the Vite production build passed.
- Desktop and mobile Playwright preview passed 8 cases with 6 live-only cases skipped. The live suite passed 12 cases against the production preview, FastAPI, and an isolated PostgreSQL 18 instance. The 2 mock-only GitHub cases ran in preview.
- The original PostgreSQL 17 regression run passed 76 cases. A focused run after the final reproducibility test was added passed all 6 Phase 6 backend tests against PostgreSQL 17.
- During Compose recreation a later full run hit PostgreSQL connection errors after Docker Desktop stalled. The final suite passed all 77 cases against isolated PostgreSQL 18, including Alembic upgrade, rollback, and re-upgrade. The isolated database reported `0004_risk` at head and no schema drift.
- Both Compose images built. The Docker Desktop engine returned HTTP 500 during the restart and did not restore the original `8080` endpoint during verification. The production preview on `127.0.0.1:4183` serves API `0.6.0` against the isolated database, with local experimental inference enabled for review. The model registry rejected an unauthenticated request.

## Files changed

- Added `backend/app/ml/` for the corpus, dataset validation, grouping and metrics, EDA, training, explanation, API, and trusted release manifest, artifact and digest.
- Updated `backend/app/main.py`, `backend/app/settings.py`, and `backend/pyproject.toml` to register the service and separate training from serving dependencies. Updated `backend/Dockerfile`, `docker-compose.yml`, and `.env.example` for local serving and opt-in configuration. Phase 6 uses the existing persisted vector and requires no database revision.
- Added `frontend/src/pages/ModelEvaluation.tsx`, `frontend/src/services/ml.ts`, and `frontend/src/features/risk/ExperimentalPrediction.tsx`. Updated `frontend/src/App.tsx`, `frontend/src/features/auth/ProtectedRoute.tsx`, `frontend/src/pages/MigrationRisk.tsx`, `frontend/src/pages/Workspace.tsx`, and `frontend/src/styles/index.css`.
- Added `backend/tests/test_ml.py`, `backend/tests/test_ml_api.py`, and `frontend/e2e/ml.spec.ts`. Updated README, architecture, API contracts, roadmap and the research documentation linked above.
