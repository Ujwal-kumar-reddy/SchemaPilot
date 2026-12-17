# SchemaPilot experimental risk classifier

**Intended use.** Explore three-class migration review labels and explanations for paired PostgreSQL schemas. Use alongside the separate deterministic findings and underlying schema evidence. The classification ranks the model's association with authored scenarios. Decisions about actual deployments require the rollout plan and production evidence omitted here.

**Inputs and outputs.** One validated `migration-features.v1` vector. The service returns a class, raw class scores, version and schema identifiers, signed permutation Shapley estimates with their baseline, and any features outside the observed development range. Scores and explanations refer to the selected class where indicated. The attribution values describe the fitted model's response to feature changes under an interventional background, with no causal interpretation.

**Availability.** Experimental inference requires `ML_EXPERIMENTAL_ENABLED=true`. Without that setting or a compatible artifact, the API reports unavailability and the deterministic report stays accessible. The evaluation workspace can read packaged model metadata while serving is disabled. The registry reads only its trusted release directory, requires the code-owned release digest, and checks compatible runtime library versions before deserializing. Repository uploads have no model registration path. [Scikit-learn model persistence](https://scikit-learn.org/stable/model_persistence.html)

**Authenticated API.** `GET /api/v1/ml/models` exposes release metrics and serving availability. `POST /api/v1/ml/predictions` accepts the vector directly and requires a permitted Origin. `GET /api/v1/ml/analyses/{analysis_id}/prediction` uses the saved vector and checks ownership of both snapshots. Input errors return 422, ownership failures return 404, and unavailable inference returns 503.

**Evidence.** [Dataset provenance](dataset-card.md) · [Evaluation](evaluation-report.md) · [Errors](error-analysis.md) · [Release manifest](evaluation/results.json)

**Release.** `logistic-18b63e46f119` bundles the complete variance filter, fitted scaler, multinomial logistic estimator, and development reference matrix. The manifest records the artifact hash, dataset checksum, training date, seed, hyperparameters, candidate metrics, and dependency versions. The synthetic holdout macro F1 was 0.333, and high-risk recall was 0 of 3. This release is unsuitable for deciding whether to approve a migration.

**Phase 6.1 reliability.** The packaged classifier missed all eight high cases in the new authored stress test. The offline decision tree found four and issued five false high alerts. Serving continues to require explicit opt-in and keeps the original artifact. The registry and prediction responses now identify deterministic findings as the primary assessment. [Phase 6.1 report](../phase-6.1.md)

**Phase 10 deployment boundary.** The standard production image does not install the experimental inference runtime and production Compose disables serving. The package retains the original artifact and release metadata so the evaluation report remains accessible. Controlled demonstrations can opt into the pinned experimental runtime on an isolated instance. [Deployment runbook](../deployment.md)
