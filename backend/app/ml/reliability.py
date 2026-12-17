"""Preserve the Phase 6 release and run the locked Phase 6.1 research benchmark."""
import argparse
import hashlib
import importlib.metadata
import json
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.base import clone
from sklearn.model_selection import ParameterGrid
from xgboost import __version__ as xgboost_version

from .dataset import CLASSES, FEATURE_NAMES, ordered_features
from .protocol import ORDER, SEED, grouped_folds, measurements
from .reliability_data import DOCS, EXTENSION, extended_features, legacy_inputs, partition_inputs, stress_examples
from .service import Registry
from .train import candidates, pipeline, write_json

VARIANTS = ("v1", "extended", "extended_group_weighted")
THRESHOLDS = (.20, .25, .30, .35)
DEFAULT_OUTPUT = DOCS / "reliability"


def decode(scores, threshold=None):
    decision = scores.argmax(axis=1)
    return decision if threshold is None else np.where(scores[:, 2] >= threshold, 2, decision)


def assess(y, scores, threshold=None):
    return measurements(y, scores, decode(scores, threshold))


def objective(metrics):
    high = metrics["classes"]["high"]
    return high["recall"] or 0, high["precision"] or 0, metrics["macro_f1"]


def admissible(candidate, baseline):
    recall, precision, macro = objective(candidate)
    old_recall, old_precision, old_macro = objective(baseline)
    return (recall >= old_recall and precision >= old_precision and macro >= old_macro - .03
            and (recall > old_recall or precision > old_precision or macro > old_macro))


def threshold_choice(y, scores):
    baseline = assess(y, scores)
    allowed = []
    for threshold in THRESHOLDS:
        report = assess(y, scores, threshold)
        recall, precision, macro = objective(report)
        if recall > objective(baseline)[0] and precision >= .50 and macro >= baseline["macro_f1"] - .03:
            allowed.append((objective(report), threshold))
    return max(allowed, default=(None, None))[1]


def group_weights(groups):
    support = Counter(groups)
    return np.asarray([len(groups) / (len(support) * support[group]) for group in groups])


def fit_model(template, params, x, y, groups, weighted):
    model = clone(template).set_params(**params)
    fit_params = {"model__sample_weight": group_weights(groups)} if weighted else {}
    return model.fit(x, y, **fit_params)


def fit_variant(name, variant, x, y, groups, validation_x, validation_y, folds):
    estimator, grid = candidates()[name]
    template = pipeline(name, estimator)
    weighted = variant == "extended_group_weighted"
    best = None
    trials = []
    for params in ParameterGrid(grid):
        oof = np.zeros((len(y), 3))
        scores = []
        for train, valid in folds:
            model = fit_model(template, params, x[train], y[train], groups[train], weighted)
            oof[valid] = model.predict_proba(x[valid])
            scores.append(assess(y[valid], oof[valid])["macro_f1"])
        mean = float(np.mean(scores))
        trials.append({"params": params, "fold_macro_f1": scores, "mean": mean})
        if best is None or mean > best[0]:
            best = (mean, params, oof)
    _, params, oof = best
    model = fit_model(template, params, x, y, groups, weighted)
    scores = model.predict_proba(validation_x)
    candidate_threshold = threshold_choice(y, oof) if name != "dummy" else None
    argmax = assess(validation_y, scores)
    threshold_report = assess(validation_y, scores, candidate_threshold) if candidate_threshold is not None else None
    threshold = candidate_threshold if threshold_report and admissible(threshold_report, argmax) else None
    return model, threshold, {
        "params": params, "trials": trials, "oof": assess(y, oof),
        "validation_argmax": argmax, "oof_threshold_candidate": candidate_threshold,
        "validation_threshold_candidate": threshold_report, "locked_threshold": threshold,
        "validation": assess(validation_y, scores, threshold),
    }


def collect():
    legacy, split = legacy_inputs()
    stress = list(stress_examples())
    lock = partition_inputs(legacy, stress, split)
    lock["protocol"] = "phase-6.1.v1"
    lock["phase6_dataset_sha256"] = hashlib.sha256((DOCS / "dataset/pg17-authored-scenarios.v1.jsonl").read_bytes()).hexdigest()
    lock["seed"] = SEED
    lock["variants"] = list(VARIANTS)
    lock["threshold_grid"] = list(THRESHOLDS)
    lock["feature_order"] = [*FEATURE_NAMES, *EXTENSION]
    lock["protocol_sha256"] = hashlib.sha256(Path(__file__).read_text(encoding="utf-8").encode()).hexdigest()
    return {row.id: row for row in [*legacy, *stress]}, stress, lock


def prepare(output):
    _, stress, lock = collect()
    output.mkdir(parents=True, exist_ok=True)
    path = output / "cohort-lock.json"
    if path.exists() and json.loads(path.read_text(encoding="utf-8")) != lock:
        raise ValueError("The existing cohort lock differs. Version the protocol before changing the experiment.")
    write_json(path, lock)
    (output / "stress-scenarios.jsonl").write_text("".join(row.model_dump_json() + "\n" for row in stress),
                                                 encoding="utf-8", newline="\n")
    return lock


def cohort(rows, scores, threshold):
    truth = np.asarray([CLASSES.index(row.label) for row in rows])
    selected = decode(scores, threshold)
    return {
        "metrics": assess(truth, scores, threshold),
        "predictions": [{"id": row.id, "actual": row.label, "predicted": CLASSES[pred],
                         "provenance": row.source_kind, "scores": dict(zip(CLASSES, map(float, raw), strict=True))}
                        for row, pred, raw in zip(rows, selected, scores, strict=True)],
    }


def run(output):
    rows, _, lock = collect()
    if json.loads((output / "cohort-lock.json").read_text(encoding="utf-8")) != lock:
        raise ValueError("Missing or mismatched pre-fit cohort and protocol lock")
    training = [rows[id_] for id_ in lock["training"]]
    validation = [rows[id_] for id_ in lock["validation"]]
    target = lambda items: np.asarray([CLASSES.index(row.label) for row in items])
    groups = np.asarray([lock["groups"][row.id] for row in training])
    y, validation_y = target(training), target(validation)
    folds = grouped_folds(y, groups, 3)
    development, fitted = {}, {}
    for name in ORDER:
        best = None
        variants = {}
        for variant in VARIANTS if name != "dummy" else ("v1",):
            featurize = ordered_features if variant == "v1" else extended_features
            matrix = lambda items: np.asarray([featurize(row.features if variant == "v1" else row) for row in items], dtype=float)
            model, threshold, metrics = fit_variant(name, variant, matrix(training), y, groups, matrix(validation), validation_y, folds)
            variants[variant] = metrics
            if best is None or admissible(metrics["validation"], variants[best]["validation"]):
                best = variant
                fitted[name] = (model, threshold, variant)
        development[name] = {"selected_variant": best, "variants": variants}
    winner = max(ORDER, key=lambda name: objective(development[name]["variants"][development[name]["selected_variant"]]["validation"]))
    history = {"rationale": "Use grouped validation high recall, high precision, macro F1, then candidate order.",
               "selected_model": winner, "candidates": development,
               "folds": [{"train": [training[i].id for i in train], "validation": [training[i].id for i in valid]} for train, valid in folds]}
    write_json(output / "selection-lock.json", history)

    # The stress features and labels are first passed to the locked evaluation here.
    test = [rows[id_] for id_ in lock["new_holdout"]]
    if set(target(test)) != {0, 1, 2}:
        raise ValueError("Stress holdout does not cover all three labels")
    x1 = np.asarray([ordered_features(row.features) for row in test])
    x2 = np.asarray([extended_features(row) for row in test])
    frozen = Registry(True)
    frozen_scores = np.asarray([[value.scores[label] for label in CLASSES] for row in test for value in [frozen.predict(row.features)]])
    holdout = {"phase6_frozen": cohort(test, frozen_scores, None)}
    scores = {"phase6_frozen": (frozen_scores, None)}
    for name, (model, threshold, variant) in fitted.items():
        scores[name] = (model.predict_proba(x1 if variant == "v1" else x2), threshold)
        holdout[name] = cohort(test, *scores[name])
    for name, (matrix, threshold) in scores.items():
        strata = {}
        for source in sorted({row.source_kind for row in test}):
            indices = [idx for idx, row in enumerate(test) if row.source_kind == source]
            strata[source] = cohort([test[idx] for idx in indices], matrix[indices], threshold)["metrics"]
        holdout[name]["strata"] = strata
    previous = json.loads((DOCS / "evaluation/results.json").read_text(encoding="utf-8"))
    write_json(output / "results.json", {
        "status": "experimental", "selected_model": winner, "promotion": "withheld",
        "calibrated": False, "calibration_reason": "No independently reviewed labels or adequately supported calibration cohort.",
        "python_dependencies": {name: importlib.metadata.version(name) for name in ("numpy", "scipy", "scikit-learn")} | {"xgboost": xgboost_version},
        "original_phase6_holdout": previous["models"][previous["selected"]]["test"],
        "stress_class_support": dict(Counter(row.label for row in test)),
        "stress_groups": sorted({lock["groups"][row.id] for row in test}),
        "stress_results": holdout,
    })
    return winner


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--prepare", action="store_true", help="Pin the corpus, partitions and protocol before training.")
    args = parser.parse_args()
    print(prepare(args.output)["cohort_sha256"] if args.prepare else run(args.output))
