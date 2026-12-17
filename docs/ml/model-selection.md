# Model selection

Candidates are considered in ascending complexity from the dummy prior, logistic regression, a decision tree, random forest and XGBoost. A challenger replaces the incumbent only if validation macro F1 rises by at least 0.04, high-risk recall and macro precision hold or improve, and multiclass Brier loss rises by at most 0.05. The grouped CV standard deviation documents instability. The selected model is locked before computing synthetic held-out results.

This is a research selection rule. Promotion beyond experimental use requires a different independently labeled, representative cohort with enough high-risk groups to characterize uncertainty. No production promotion is available in this release.

`logistic-18b63e46f119` is the locked release, with `C=1`. It improved on the dummy by 0.114 validation macro F1 and 0.500 validation high-risk recall. Its validation Brier loss was 0.585, compared with 0.685–0.744 for the three more complex candidates. Those candidates exceeded the prespecified 0.05 additional loss tolerance. The 0.139 grouped CV standard deviation signals that the selected classifier's development results are unstable. Synthetic holdout high-risk recall was 0 of 3. This supports research access only. [Selection lock](evaluation/selection-lock.json)
