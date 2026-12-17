# Phase 6.1 · ML reliability

Phase 6.1 adds a versioned, grouped stress test, a public-source intake queue, and offline experiments that distinguish structural signals from evidence about deployment context. The original training data, published results, approved artifact, and Phase 5 feature contract are preserved. The existing opt-in model now tells users to use deterministic findings as the primary assessment. This experiment did not supply independent review labels or production outcomes.

## Dataset and protocol

The original 29 training and 7 validation examples were reused. The 9 disclosed Phase 6 holdout cases were retired. The fresh stress set contains **22 labeled fixtures in 20 connected groups**. It contains 7 low, 7 medium and 8 high cases. Eleven cases adapt mechanisms from public technical guidance, and eleven use original fictional premises. Both strata use project-authored scenario labels. Two additional examples lack enough context for a class and were excluded from scoring. Two published Django migration scripts remain in the unlabeled intake queue. None of these new cases entered fitting or selection.

The lock joins related cases by family, anonymous structural change shape, and identical Phase 5 input. No labeled stress cases connected to the original corpus under those checks. The full union contained two repeated family buckets, two repeated shape buckets and twelve repeated feature-vector buckets. Exact duplicate pairs were rejected by the audit. Group membership limits known structural leakage. It cannot guarantee that every plausible real-world lineage or semantic similarity was captured.

## Results

All five refits used fold-local preprocessing and the same group-aware validation protocol. Only logistic regression selected the structural extension. No model retained inverse-group weighting or a lowered high-review threshold. Each high-risk validation recall of 0.500 represents one of two cases. Full results include per-class precision, recall, F1, raw scores, candidate parameters, and confusion matrices. [Experiment history](ml/experiment-history.md) · [Validation](ml/reliability/selection-lock.json) · [All holdout metrics](ml/reliability/results.json)

| Candidate | Validation macro F1 | Validation high precision / recall | New holdout macro F1 | New holdout high precision / recall | New holdout raw Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen Phase 6 logistic | — | — | 0.325 | Unavailable / 0.000 | 0.914 |
| Dummy | 0.148 | Unavailable / 0.000 | 0.161 | Unavailable / 0.000 | 0.666 |
| Logistic regression | 0.556 | 0.500 / 0.500 | 0.308 | Unavailable / 0.000 | 0.812 |
| Decision tree | 0.389 | 1.000 / 0.500 | **0.486** | **0.444 / 0.500** | 0.604 |
| Random forest | 0.389 | 1.000 / 0.500 | 0.475 | 0.600 / 0.375 | 0.620 |
| XGBoost | 0.389 | 1.000 / 0.500 | 0.333 | 0.500 / 0.125 | 0.789 |

The original published holdout result was 0.333 macro F1 with zero high recall. The fair comparison uses both the frozen model and the refits on the **same new cohort**. The selected decision tree improved macro F1 by 0.161 there and caught four additional high cases, while issuing five false high alerts. It caught one of three high cases in the public-guidance stratum and three of five in the authored-fixture stratum. This is descriptive evidence of differences across these fixtures. The cohort is too small and too dependent on author assumptions to estimate production generalization or calibrate scores. High precision is unavailable for models that never predicted high.

### Decision tree confusion matrix

| Actual / predicted | Low | Medium | High |
| --- | ---: | ---: | ---: |
| Low | 5 | 0 | 2 |
| Medium | 2 | 2 | 3 |
| High | 2 | 2 | 4 |

### Reliability decision

The new model stays offline. Use deterministic findings as the primary assessment and verify deployment context separately. A useful next cohort needs adjudicated risk labels, independently sourced migration families, and reliable pre-deployment records of data invariants, consumer compatibility, and step ordering. [Review rubric and audit](ml/phase-6.1-audit.md) · [Public intake queue](ml/reliability/public-intake.md) · [Individual error analysis](ml/error-analysis.md#phase-61-reliability-audit)

## Verification

- Backend regression passed all 82 tests on isolated PostgreSQL 18. Alembic reported `0004_risk` at head with no schema drift. This phase adds no migration.
- Frontend unit tests passed all 11 cases. TypeScript and the production build passed.
- Desktop and mobile Playwright passed 8 preview cases and 12 live cases. Preview skipped 6 live-only cases, and the live run skipped 2 mock-only GitHub cases. The live run used the production preview and real PostgreSQL on local port `4184`.
- The cohort, validation lock and stress results reproduced byte for byte. Compose configuration validation passed. The experiment uses the existing dependencies.
