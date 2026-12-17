# Phase 6.1 audit and protocol

## Findings before implementation

Phase 6 has reproducible inputs, fold-local preprocessing, family and vector grouping, explicit synthetic provenance, and a locked validation selection. Its 45 authored rows and 23 connected groups do not support a reliability or calibration claim. Validation had three connected groups. Each high-risk holdout example represents one decision and three total misses. The corpus labels describe stated application and rollout conditions, while the features primarily count structural changes. Similar feature vectors can carry different labels. Balanced row counts conceal differences in group support and rare mechanisms. The existing release is already experimental and disabled by default.

The available public PostgreSQL, Django and GitLab materials document migration operations and strategies. They generally omit paired schemas, deployment context, and independently reviewed labels or outcomes for each record. The experiment can use original SQL fixtures informed by these public references as a separately attributed stress cohort. These are authored scenarios. Publicly documented mechanisms and reviewer-approved risk labels are different provenance fields. This work has no independent reviewers or outcome corpus.

The original holdout is retired from fitting, validation, threshold selection, and new evaluation. Its previously reported errors inform general hypotheses only. The new scripts and outputs have separate paths and will leave the published Phase 6 corpus, scores and model byte-for-byte intact.

## Rubric and evidence collection

| Label | Required scenario evidence |
| --- | --- |
| Low | The stated rollout preserves supported clients, required data and integrity. Routine checks fit the operational constraints. |
| Medium | A specific unresolved operating condition needs verification, backfill, a compatibility step or a rollout gate. A feasible mitigation is available within the stated constraints. |
| High | Positive evidence shows a supported workload would violate compatibility, integrity, retention, or an explicit outage constraint under the stated ordering. A feasible safeguard is absent from the proposed plan. |
| Unresolved | Evidence cannot distinguish the classes. Keep the case for adjudication and exclude it from scoring. |

For future intake, record the repository and immutable revision, original migration path and source license, PostgreSQL version, before/after schema, ordering, affected workload, data assumptions and label evidence. Obtain two independent rubric ratings with decision notes, reconcile disagreements with a third reviewer, and deduplicate connected repository and migration families before partitioning. Keep expert reviews, public technical evidence, synthetic fixtures, and observed outcomes distinct. Do not infer outcomes from successful merges or repository activity.

## Locked experiment

Use the original 29/7 training and validation division, and fit only on original training folds. Retrain the prior dummy, logistic regression, decision tree, random forest and XGBoost. Compare v1 with an offline-only structural extension that distinguishes operation types and required default removal. Add inverse group mass as a training-only ablation to account for repeated examples from the same connected group. Effective class mass can change if groups have different class mixes. Preserve unweighted evaluation and report measured weighted results. No class weighting.

Each variant uses the best grouped training CV macro F1 from the existing grids. A high-review threshold is considered from 0.20, 0.25, 0.30 and 0.35 using grouped out-of-fold scores only. A threshold must improve high recall over argmax, deliver high precision at least 0.50, and lose at most 0.03 macro F1. Select it by high recall, then high precision, then macro F1. Keep a variant or policy change only when its grouped validation macro F1 stays within 0.03 of the current candidate, high recall and precision do not fall, and at least one of those three metrics improves. Compare model families by high recall, high precision and macro F1, then favor lower complexity. Keep the winner descriptive and experimental.

Record a source-and-split lock before fitting. The new authored corpus is stress-test input only. Quarantine cases connected to any original example by family, change shape or exact vector. Link the new cohort by source-pattern family, anonymous operation pattern, and model input vector within the union of old and new rows. Omit unresolved labels. Never select a model or threshold using this cohort. Report each provenance stratum and paired comparisons with the frozen model on exactly the same new cases. Original results remain historical, with no direct claim of improvement from comparing different holdouts.

No serving promotion without independent representative labels and meaningful group-level evaluation. Sparse cohort support makes calibration exploratory. Report descriptive raw Brier loss and coverage, with no fitted calibration. Deterministic findings remain the primary assessment mechanism.
