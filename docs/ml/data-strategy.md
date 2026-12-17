# ML data strategy

The initial target is the risk class assigned to a migration under a specified deployment scenario. The scoring unit is an old schema, a proposed new schema, and the deployment context available before rollout. Observed incidents can inform evidence when independently verifiable. Risk labels describe the reviewed scenario and provide no estimate of production failure probability.

| Class | Label definition |
| --- | --- |
| Low | Changes are backward-compatible under the stated deployment order and normal operating conditions. Routine verification is sufficient. |
| Medium | A material risk depends on data state, load or coordination, or needs a staged rollout or runtime check to resolve. A mitigation path is plausible under the stated constraints. |
| High | Available evidence supports likely destructive, incompatible or operationally disruptive effects unless the migration is redesigned or protected by specific safeguards. |

Use two independent reviewers for an initial adjudicated subset. Capture rationale, agreement, context and provenance. Mark insufficient context for adjudication and exclude unresolved labels from supervised evaluation. Keep observed historical examples, expert-labeled scenarios and synthetic cases separately tracked. Limit synthetic use to labeled development experiments and stress tests. Confirm data rights and redact sensitive material before ingestion. Include realistic borderline cases with shared structural changes and differing compatibility, backfill or dependency evidence.

Each record should identify its family, repository lineage, dialect, source and snapshot fingerprint, label rationale and confidence. Audit missing context and duplicate or near-duplicate changes, class distribution, change families and coverage. A versioned dictionary will define feature types, units, null handling and domain validity. Candidate signals include object, index, key and dependent query counts, type and nullability changes and contextual compatibility. Derive them deterministically from normalized evidence available before deployment. Exclude reviewer rationale, outcome proxies and post-deployment evidence from features.

Group related changes and repository lineages before splitting. Keep test groups locked, use grouped and class-aware validation where feasible, and compare a simple baseline and all four requested models. Use macro F1 for selection with per-class recall, calibration, confusion matrices and subgroup review. Inspect errors and overfitting for every candidate. Report accuracy, precision, recall, per-class F1, PR-AUC and ROC-AUC when class support permits. Fit transforms on training data only and calibrate using separate validation evidence. Keep all feature and model artifacts versioned. Use SHAP when supported and distinguish an attribution from a causal finding.

Predefine minimum sample and coverage requirements when reviewing the candidate corpus. If the representative holdout is inadequate, report model availability as experimental or unavailable. Phase 6 used an explicitly synthetic corpus. The actual provenance, tested features and evaluation limits are documented in the [dataset card](dataset-card.md) and [evaluation report](evaluation-report.md).
