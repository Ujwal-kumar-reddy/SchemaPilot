# Training methodology

The experiment estimates agreement with labels authored for PostgreSQL 17 change-review scenarios. Inference uses the paired schema structures available before rollout. The data does not establish how often a migration fails or the risk for a particular production system.

1. Parse the two schemas through Phase 4, validate and reproduce each saved `migration-features.v1` vector, and detect duplicate pairs before any fit.
2. Link families, approximate identifier-independent change shapes and exactly equivalent feature vectors into indivisible connected groups. Select the closest class-balanced allocation among 128 seeded `StratifiedGroupKFold` attempts using class counts and group IDs alone. Reserve one fold for validation, one for a fixed synthetic holdout, and three for training. Save every assignment to the [split manifest](evaluation/split.json).
3. Fit initial candidates on training data. On the training partition only, use three class-complete group folds for grid search by macro F1. The improvement grids constrain logistic strength, decision-tree size and minimum leaf support, random-forest size of leaves and depth, or boosting depth, learning rate and rounds. These controls address sparse structural signals and heterogeneous context, with full grid and CV dispersion recorded in [results.json](evaluation/results.json).
4. Keep a tuned setting if validation macro F1 and high-risk recall both preserve or improve the initial candidate. Select across candidate families using the predeclared criteria in [model selection](model-selection.md), and persist that decision before generating holdout predictions.
5. Refit each fixed candidate on training plus validation. Generate all candidates' held-out predictions once in the release run. Keep the disclosed holdout fixed for reproducibility. New model tuning needs a new untouched assessment cohort.

The environment uses single-threaded model fits and seed 921. Logistic regression standardizes numeric data inside its fitted pipeline. Learned variance filtering runs inside each non-baseline pipeline. No class reweighting is applied because the corpus is balanced by design. There is no independent calibration set with adequate group support. Calibration requires at least 30 independent validation groups under this protocol and an improvement against raw scores. This release reports raw scores, reliability curves, and multiclass Brier loss.

The release uses NumPy 2.2.6, SciPy 1.18.1, scikit-learn 1.6.1, XGBoost 3.0.2, SHAP 0.47.2, SQLGlot 30.40.0, NetworkX 3.7, and Pydantic 2.14.4. SciPy reports that it ignores scikit-learn's legacy `iprint` verbosity option. The solver still returns fitted parameters. The release records the original environment for comparison.

From the project root on Windows, with the backend virtual environment activated or referenced directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -e "./backend[test,ml-train]"
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m app.ml.train --root .\.venv\ml-replay
```

Use `--dataset docs/ml/dataset/pg17-authored-scenarios.v1.jsonl` to replay the serialized input. Record dependency versions from the manifest when comparing runs. The trainer saves results and the pipeline to its output root. Only the reviewed release and digest in application source can serve inference.

## Phase 6.1 reliability replay

The new experiment reuses the original development split, excludes the historical holdout, and applies the [locked protocol](phase-6.1-audit.md#locked-experiment). The offline extension uses normalized snapshots only. It leaves the production feature contract and Phase 6 release unchanged.

```powershell
$env:OMP_NUM_THREADS = "1"
$env:OPENBLAS_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m app.ml.reliability --prepare --output .venv/phase61-replay
.\.venv\Scripts\python.exe -m app.ml.reliability --output .venv/phase61-replay
```

The first command records the data, feature definitions by name, protocol hash and split. The second writes the selection lock before it scores the stress set. Use the existing holdout for reproducibility only. New optimization requires an untouched cohort. [Experiment history](experiment-history.md)
