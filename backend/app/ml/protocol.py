"""Frozen evaluation protocol and metrics for synthetic scenarios."""
from collections import Counter

import numpy as np
from sklearn.metrics import (
    accuracy_score, average_precision_score, confusion_matrix, precision_recall_fscore_support, roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold

from .dataset import CLASSES

SEED = 921
ORDER = ("dummy", "logistic", "tree", "forest", "xgboost")


def grouped_folds(labels, groups, count):
    """Find a stable class-complete group allocation before fitting any candidate."""
    labels, groups = np.asarray(labels), np.asarray(groups)
    if len(set(groups)) < count:
        raise ValueError("Insufficient independent groups")
    expected = np.bincount(labels, minlength=3) / count
    best = None
    for seed in range(SEED, SEED + 128):
        folds = list(StratifiedGroupKFold(count, shuffle=True, random_state=seed).split(labels, labels, groups))
        if any(len(set(labels[valid])) != 3 or len(set(labels[train])) != 3 for train, valid in folds):
            continue
        loss = sum(np.square(np.bincount(labels[idx], minlength=3) - expected).sum() for _, idx in folds)
        if best is None or loss < best[0]:
            best = (loss, folds)
    if best is None:
        raise ValueError("No class-complete grouped split is possible")
    return best[1]


def partitions(labels, groups):
    folds = grouped_folds(labels, groups, 5)
    validation, test = folds[0][1], folds[1][1]
    train = np.concatenate([fold[1] for fold in folds[2:]])
    return np.sort(train), validation, test


def measurements(y, scores, decoded=None):
    if decoded is None:
        decoded = scores.argmax(axis=1)
    precision, recall, f1, support = precision_recall_fscore_support(y, decoded, labels=[0, 1, 2], zero_division=0)
    onehot = np.eye(3)[y]
    pr = [float(average_precision_score(onehot[:, k], scores[:, k])) if len(set(onehot[:, k])) == 2 else None
          for k in range(3)]
    roc = [float(roc_auc_score(onehot[:, k], scores[:, k])) if len(set(onehot[:, k])) == 2 else None for k in range(3)]
    return {
        "accuracy": float(accuracy_score(y, decoded)), "macro_precision": float(precision.mean()),
        "macro_recall": float(recall.mean()), "macro_f1": float(f1.mean()),
        "brier": float(np.square(scores - onehot).sum(axis=1).mean()),
        "macro_average_precision": float(np.mean(pr)) if None not in pr else None,
        "macro_roc_auc": float(np.mean(roc)) if None not in roc else None,
        "confusion": confusion_matrix(y, decoded, labels=[0, 1, 2]).tolist(),
        "classes": {label: {"precision": float(precision[k]) if (decoded == k).any() else None,
                            "recall": float(recall[k]) if support[k] else None,
                            "f1": float(f1[k]) if support[k] or (decoded == k).any() else None,
                            "support": int(support[k]), "average_precision": pr[k], "roc_auc": roc[k]}
                    for k, label in enumerate(CLASSES)},
    }


def errors(rows, scores, groups, all_vectors):
    records = []
    for row, values, group, vector in zip(rows, scores, groups, all_vectors, strict=True):
        chosen = CLASSES[int(values.argmax())]
        if row.label == chosen:
            continue
        records.append({"id": row.id, "group": group, "actual": row.label, "predicted": chosen,
                        "scores": dict(zip(CLASSES, map(float, values), strict=True)),
                        "scenario": row.scenario, "rationale": row.rationale,
                        "signals": {key: value for key, value in vector.items() if value}})
    return {"misclassified": records, "high_false_positives": sum(item["predicted"] == "high" for item in records),
            "high_false_negatives": sum(item["actual"] == "high" for item in records),
            "confusions": dict(Counter(f'{item["actual"]} → {item["predicted"]}' for item in records))}


def select_candidate(validation):
    """Promote complexity only with a meaningful gain over simpler alternatives."""
    chosen = ORDER[0]
    for name in ORDER[1:]:
        candidate, incumbent = validation[name], validation[chosen]
        if (candidate["macro_f1"] >= incumbent["macro_f1"] + .04
                and candidate["classes"]["high"]["recall"] >= incumbent["classes"]["high"]["recall"]
                and candidate["macro_precision"] >= incumbent["macro_precision"]
                and candidate["brier"] <= incumbent["brier"] + .05):
            chosen = name
    return chosen
