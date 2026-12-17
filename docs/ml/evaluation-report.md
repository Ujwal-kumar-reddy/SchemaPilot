# Synthetic scenario evaluation

The release trained on 45 authored scenarios in 44 named families. Family, shape, and vector links produced 23 independent groups. The split contains 29 training examples from 14 groups, 7 validation examples from 3 groups, and 9 synthetic holdout examples from 6 groups. Every class has three holdout examples. No independently reviewed or production outcome holdout was available.

| Candidate | Grouped CV macro F1 ± SD | Initial validation F1 | Tuned validation F1 | Validation high recall | Holdout accuracy | Holdout macro precision | Holdout macro recall | Holdout macro F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dummy prior | 0.158 ± 0.006 | 0.148 | 0.148 | 0.000 | 0.333 | 0.111 | 0.333 | 0.167 |
| Logistic regression | 0.352 ± 0.139 | 0.262 | 0.262 | 0.500 | 0.444 | 0.310 | 0.444 | 0.333 |
| Decision tree | 0.353 ± 0.061 | 0.389 | 0.389 | 0.500 | 0.333 | 0.125 | 0.333 | 0.182 |
| Random forest | 0.283 ± 0.074 | 0.389 | 0.389 | 0.500 | 0.444 | 0.310 | 0.444 | 0.333 |
| XGBoost | 0.309 ± 0.067 | 0.262 | 0.389 | 0.500 | 0.444 | 0.310 | 0.444 | 0.333 |

Logistic regression improved over the dummy on synthetic validation. The larger candidates scored higher on validation macro F1, while their Brier losses exceeded the selection tolerance relative to logistic regression. Grouped CV varies sharply for logistic regression. Among the prespecified tuning grids, XGBoost improved validation F1 with depth 3, 75 trees, and a 0.2 learning rate. It still missed all three high cases after selection was locked and the candidates were refit.

## Selected model on synthetic holdout

| Actual / predicted | Low | Medium | High |
| --- | ---: | ---: | ---: |
| Low | 3 | 0 | 0 |
| Medium | 2 | 1 | 0 |
| High | 2 | 1 | 0 |

| Label | Precision | Recall | F1 | Support |
| --- | ---: | ---: | ---: | ---: |
| Low | 0.429 | 1.000 | 0.600 | 3 |
| Medium | 0.500 | 0.333 | 0.400 | 3 |
| High | Unavailable | 0.000 | 0.000 | 3 |

No holdout prediction was high. Undefined individual precision is recorded as unavailable. Macro metrics assign zero to undefined class contributions so a model receives no benefit from omitting a class.

| Candidate | Holdout macro average precision | Holdout macro ROC-AUC | Holdout Brier loss |
| --- | ---: | ---: | ---: |
| Dummy prior | 0.333 | 0.500 | 0.667 |
| Logistic regression | 0.458 | 0.519 | 0.776 |
| Decision tree | 0.421 | 0.556 | 0.649 |
| Random forest | 0.457 | 0.593 | 0.645 |
| XGBoost | 0.603 | 0.722 | 0.597 |

Average precision is the step-integrated one-vs-rest precision-recall summary. The Brier loss is the mean sum of squared differences across all three classes. Logistic regression's holdout Brier loss is worse than the dummy's. The reliability plot has only nine observations across three quantile bins per class. Calibration was not fitted and the release provides raw model scores. Higher XGBoost holdout AUC does not change the locked selection.

The release SHAP evaluation used the fitted pipeline and a development background. Destructive operations had the highest mean absolute attribution at 0.095 score units, followed by modified columns at 0.065 and dependent objects at 0.043. These associations depend on the authored examples and correlated features.

[All model metrics and tuning trials](evaluation/results.json) · [All confusion matrices](evaluation/confusion.png) · [PR, ROC and calibration plots](evaluation/discrimination-calibration.png) · [Per-case errors](error-analysis.md)

## Phase 6.1 follow-up

Phase 6.1 leaves the figures above intact. It compares the frozen release and five new refits on the same untouched grouped stress fixtures. The selected research tree reached 0.486 macro F1 with 4 of 8 high cases detected and 5 false high alerts. The evidence supports continued experimental status only. [New evaluation and cohort comparison](../phase-6.1.md)
