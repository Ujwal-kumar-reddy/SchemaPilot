"""Reproduce the authored dataset, grouped experiments and trusted release."""
import argparse
import hashlib
import importlib.metadata
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import VarianceThreshold
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, make_scorer
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier, __version__ as xgboost_version

from ..risk.schema import FEATURE_VERSION
from .corpus import VERSION
from .dataset import CLASSES, FEATURE_NAMES, audit, authored_examples, digest, load_dataset, ordered_features
from .plots import eda, evaluation_plots
from .protocol import ORDER, SEED, errors, grouped_folds, measurements, partitions, select_candidate

LIBRARIES = ("numpy", "scipy", "scikit-learn", "joblib", "pandas", "matplotlib", "shap", "sqlglot", "networkx", "pydantic")
LIMITATIONS = [
    "The model learned from authored PostgreSQL 17 scenarios. No independent labels or observed production outcomes were available.",
    "Scores express association with authored review labels. They are uncalibrated and cannot estimate production failure probability.",
    "Schema features omit live data, operational timing, application compatibility and rollout safeguards.",
]


def candidates():
    return {
        "dummy": (DummyClassifier(strategy="prior"), {}),
        "logistic": (LogisticRegression(random_state=SEED, max_iter=1500), {"model__C": [.03, .15, 1, 5]}),
        "tree": (DecisionTreeClassifier(random_state=SEED), {"model__max_depth": [2, 4], "model__min_samples_leaf": [2, 4]}),
        "forest": (RandomForestClassifier(random_state=SEED, n_jobs=1, n_estimators=120),
                   {"model__max_depth": [3, 6], "model__min_samples_leaf": [2, 4]}),
        "xgboost": (XGBClassifier(random_state=SEED, n_jobs=1, tree_method="hist", objective="multi:softprob", verbosity=0),
                    {"model__max_depth": [1, 3], "model__n_estimators": [30, 75], "model__learning_rate": [.05, .2]}),
    }


def pipeline(name, estimator):
    return Pipeline([
        ("variance", "passthrough" if name == "dummy" else VarianceThreshold()),
        ("scaler", StandardScaler() if name == "logistic" else "passthrough"),
        ("model", estimator),
    ])


def write_json(path, record):
    path.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def partition_errors(rows, groups, idx, scores):
    subset = [rows[i] for i in idx]
    values = [dict(zip(FEATURE_NAMES, ordered_features(row.features), strict=True)) for row in subset]
    return errors(subset, scores, groups[idx], values)


def train(root, source=None):
    docs = root / "docs/ml"
    evaluation, exploration = docs / "evaluation", docs / "eda"
    dataset_path = docs / "dataset" / f"{VERSION}.jsonl"
    registry = root / "backend/app/ml/artifacts"
    for folder in (evaluation, exploration, dataset_path.parent, registry):
        folder.mkdir(parents=True, exist_ok=True)
    rows = list(authored_examples()) if source is None else load_dataset(source)
    if any(row.provenance.kind != "synthetic" for row in rows):
        raise ValueError("This protocol is restricted to the synthetic experiment")
    groups, collisions = audit(rows)
    dataset_path.write_text("".join(row.model_dump_json() + "\n" for row in rows), encoding="utf-8", newline="\n")
    dataset_hash = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    x = np.asarray([ordered_features(row.features) for row in rows], dtype=np.float64)
    y = np.asarray([CLASSES.index(row.label) for row in rows])
    groups = np.asarray(groups)
    training, validation, test = partitions(y, groups)
    indices = {"training": training, "validation": validation, "test": test}
    split = {name: {"ids": [rows[idx].id for idx in part], "groups": sorted(set(groups[part])),
                    "class_support": dict(Counter(rows[idx].label for idx in part))} for name, part in indices.items()}
    write_json(evaluation / "split.json", {"dataset_sha256": dataset_hash, "splits": split})

    cv = grouped_folds(y[training], groups[training], 3)
    scorer = make_scorer(f1_score, average="macro", labels=[0, 1, 2], zero_division=0)
    fitted, outcomes, mistakes = {}, {}, {}
    for name, (estimator, grid) in candidates().items():
        baseline = pipeline(name, estimator).fit(x[training], y[training])
        initial_scores = baseline.predict_proba(x[validation])
        mistakes[name] = {"initial_validation": partition_errors(rows, groups, validation, initial_scores)}
        tuned = GridSearchCV(pipeline(name, estimator), grid, cv=cv, scoring=scorer, refit=True, error_score="raise")
        tuned.fit(x[training], y[training])
        scores = tuned.predict_proba(x[validation])
        initial, improved = measurements(y[validation], initial_scores), measurements(y[validation], scores)
        use_tuned = (improved["macro_f1"] >= initial["macro_f1"] and
                     improved["classes"]["high"]["recall"] >= initial["classes"]["high"]["recall"])
        fitted[name] = tuned.best_estimator_ if use_tuned else baseline
        mistakes[name]["validation"] = partition_errors(rows, groups, validation, scores) if use_tuned else mistakes[name]["initial_validation"]
        outcomes[name] = {
            "initial_validation": initial, "tuned_validation": improved, "validation": improved if use_tuned else initial,
            "best_grid_configuration": tuned.best_params_, "uses_tuned_configuration": bool(use_tuned),
            "cv_macro_f1": float(tuned.best_score_),
            "cv_std": float(tuned.cv_results_["std_test_score"][tuned.best_index_]),
            "trials": [{"parameters": params, "macro_f1": float(mean), "std": float(std)}
                       for params, mean, std in zip(tuned.cv_results_["params"], tuned.cv_results_["mean_test_score"],
                                                    tuned.cv_results_["std_test_score"], strict=True)],
        }

    selected = select_candidate({name: item["validation"] for name, item in outcomes.items()})
    rationale = "In order of complexity, promotion requires at least +0.04 validation macro F1, no loss of high-risk recall or macro precision, and at most +0.05 Brier loss."
    write_json(evaluation / "selection-lock.json", {"selected": selected, "rationale": rationale,
              "validation": {name: item["validation"] for name, item in outcomes.items()}})

    # The synthetic test partition first reaches a fitted model here.
    development = np.sort(np.concatenate((training, validation)))
    test_scores = None
    for name, estimator in fitted.items():
        estimator.fit(x[development], y[development])
        scores = estimator.predict_proba(x[test])
        outcomes[name]["test"] = measurements(y[test], scores)
        mistakes[name]["test"] = partition_errors(rows, groups, test, scores)
        if name == selected:
            test_scores = scores

    reference = x[development]
    model = fitted[selected]
    explanation = shap.PermutationExplainer(model.predict_proba, shap.maskers.Independent(reference), seed=SEED)
    explained = explanation(x[validation], max_evals=(len(FEATURE_NAMES) * 2 + 1) * 16, silent=True)
    importance = np.abs(explained.values).mean(axis=0)
    shap_rows = [{"feature": feature, "mean_absolute": float(values.mean()),
                  "by_class": dict(zip(CLASSES, map(float, values), strict=True))}
                 for feature, values in zip(FEATURE_NAMES, importance, strict=True)]
    shap_rows.sort(key=lambda item: (-item["mean_absolute"], item["feature"]))

    profile = eda(pd.DataFrame(x, columns=FEATURE_NAMES), rows, collisions, exploration)
    profile.update({"independent_groups": len(set(groups)), "families": len({row.family for row in rows})})
    write_json(exploration / "profile.json", profile)
    evaluation_plots(outcomes, y[test], selected, test_scores, evaluation)
    write_json(evaluation / "errors.json", mistakes)
    versions = {name: importlib.metadata.version(name) for name in LIBRARIES}
    versions["xgboost"] = xgboost_version
    configuration = {"seed": SEED, "candidates": list(ORDER), "cv_folds": 3, "primary_metric": "macro_f1",
                     "groups": "connected family, structural shape, or identical vector",
                     "calibration": "raw; fewer than 30 independent validation groups",
                     "selected_parameters": outcomes[selected]["best_grid_configuration"] if outcomes[selected]["uses_tuned_configuration"] else {}}
    version = f"{selected}-{digest([dataset_hash, configuration, versions])[:12]}"
    artifact = registry / "pipeline.joblib"
    joblib.dump({"pipeline": model, "reference": reference}, artifact, compress=3)
    manifest = {
        "model_version": version, "feature_schema": FEATURE_VERSION, "dataset_version": VERSION,
        "dataset_sha256": dataset_hash, "trained_at": datetime.now(UTC).isoformat(),
        "status": "experimental", "selected": selected, "configuration": configuration, "dependencies": versions,
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(), "selection_rationale": rationale,
        "models": outcomes, "splits": split, "importance": shap_rows, "limitations": LIMITATIONS,
        "provenance": profile["provenance"], "class_distribution": profile["class_distribution"],
    }
    write_json(registry / "manifest.json", manifest)
    write_json(evaluation / "results.json", manifest)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Output workspace. Use a scratch directory to replay the release.")
    parser.add_argument("--dataset", type=Path)
    args = parser.parse_args()
    print(train(args.root, args.dataset)["model_version"])
