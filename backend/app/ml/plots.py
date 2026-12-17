from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.metrics import precision_recall_curve, roc_curve

from .dataset import CLASSES


def save(figure, path):
    figure.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(figure)


def eda(frame, rows, collisions, folder):
    labels = pd.Series([row.label for row in rows], name="scenario_label")
    distribution = labels.value_counts().reindex(CLASSES, fill_value=0)
    correlation = frame.corr(method="spearman")
    figure, axes = plt.subplots(1, 2, figsize=(13, 4), layout="constrained")
    distribution.plot.bar(ax=axes[0], title="Authored scenarios by label", color="#18816a", rot=0)
    axes[0].set_ylabel("Scenarios")
    frame.mean().sort_values().plot.barh(ax=axes[1], title="Mean value of each feature", color="#18816a")
    save(figure, folder / "overview.png")

    axes = frame.hist(figsize=(14, 12), bins=range(int(frame.max().max()) + 2), grid=False, color="#18816a")
    for axis in axes.flat:
        if axis.get_visible():
            axis.set_title(axis.get_title().replace("_", " "), fontsize=8)
    figure = axes.flat[0].figure
    figure.suptitle("Feature distributions across authored scenarios")
    figure.tight_layout()
    save(figure, folder / "distributions.png")

    means = frame.groupby(labels).mean().reindex(CLASSES)
    standardized = (means - frame.mean()) / frame.std().replace(0, np.nan)
    figure, axes = plt.subplots(1, 2, figsize=(16, 8), layout="constrained", width_ratios=(3, 1))
    for axis, values, title, limit in zip(axes, (correlation, standardized.T),
                                         ("Spearman feature correlation", "Class means in standard deviations"), (1, 2), strict=True):
        image = axis.imshow(values, cmap="RdBu_r", vmin=-limit, vmax=limit)
        axis.set_xticks(range(len(values.columns)), values.columns, rotation=70, ha="right", fontsize=7)
        axis.set_yticks(range(len(values.index)), values.index, fontsize=7)
        axis.set_title(title)
        figure.colorbar(image, ax=axis, shrink=.6)
    save(figure, folder / "relationships.png")

    q1, q3 = frame.quantile(.25), frame.quantile(.75)
    widths = q3 - q1
    outliers = ((frame.lt(q1 - 1.5 * widths) | frame.gt(q3 + 1.5 * widths)) & (widths > 0)).sum()
    links = [(left, right, float(correlation.loc[left, right])) for index, left in enumerate(correlation)
             for right in correlation.columns[index + 1:] if abs(correlation.loc[left, right]) >= .85]
    return {"rows": int(len(frame)), "features": len(frame.columns), "missing": frame.isna().sum().to_dict(),
            "class_distribution": distribution.to_dict(), "provenance": dict(Counter(row.provenance.kind for row in rows)),
            "constants": [name for name in frame if frame[name].nunique() == 1],
            "near_duplicates": collisions, "exact_schema_duplicates": 0, "nonzero_iqr_outliers": outliers.to_dict(),
            "strong_correlations": links, "class_means": means.to_dict()}


def confusion_plot(outcomes, folder):
    figure, axes = plt.subplots(1, len(outcomes), figsize=(14, 3.5), layout="constrained")
    maximum = max(np.asarray(outcome["test"]["confusion"]).max() for outcome in outcomes.values())
    for axis, (name, outcome) in zip(axes, outcomes.items(), strict=True):
        matrix = np.asarray(outcome["test"]["confusion"])
        axis.imshow(matrix, cmap="Greens", vmin=0, vmax=maximum)
        for (row, column), count in np.ndenumerate(matrix):
            axis.text(column, row, str(count), ha="center", va="center", color="white" if count > maximum * .65 else "black")
        axis.set(xticks=range(3), yticks=range(3), xticklabels=CLASSES, yticklabels=CLASSES, title=name, xlabel="Predicted")
    axes[0].set_ylabel("Actual")
    figure.suptitle("Synthetic holdout confusion matrices")
    save(figure, folder / "confusion.png")


def evaluation_plots(outcomes, labels, selected, test_scores, folder):
    confusion_plot(outcomes, folder)
    figure, axes = plt.subplots(1, 3, figsize=(13, 3.8), layout="constrained")
    for index, label in enumerate(CLASSES):
        target, score = (labels == index).astype(int), test_scores[:, index]
        if len(set(target)) < 2:
            continue
        precision, recall, _ = precision_recall_curve(target, score)
        false_positive, true_positive, _ = roc_curve(target, score)
        fraction, mean = calibration_curve(target, score, n_bins=3, strategy="quantile")
        axes[0].step(recall, precision, where="post", label=label)
        axes[1].step(false_positive, true_positive, where="post")
        axes[2].plot(mean, fraction, marker="o")
    axes[0].set(xlabel="Recall", ylabel="Precision", title="Precision-recall")
    axes[1].set(xlabel="False positive rate", ylabel="True positive rate", title="ROC")
    axes[2].set(xlabel="Mean model score", ylabel="Observed label fraction", title="Reliability (3 quantile bins)")
    for axis in axes[1:]:
        axis.plot([0, 1], [0, 1], color="gray", linestyle=":", alpha=.65)
    axes[0].legend(loc="lower left")
    figure.suptitle(f"{selected} · one-vs-rest · synthetic holdout")
    save(figure, folder / "discrimination-calibration.png")
