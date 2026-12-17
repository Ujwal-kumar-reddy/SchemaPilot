import json
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ml.dataset import CLASSES, FEATURE_NAMES, Example, audit, authored_examples, load_dataset, ordered_features, parse
from app.ml.service import RELEASE_DIR, ModelUnavailable, Registry
from app.risk.engine import assess

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "docs/ml/dataset/pg17-authored-scenarios.v1.jsonl"


@pytest.fixture(scope="module")
def corpus():
    return load_dataset(CORPUS)


def test_dataset_parity_provenance_and_collisions(corpus):
    assert corpus == list(authored_examples())
    assert Counter(row.label for row in corpus) == {"low": 15, "medium": 15, "high": 15}
    groups, collisions = audit(corpus)
    assert len(set(groups)) < len(corpus)
    assert collisions["shape"] and collisions["vector"]
    mapping = dict(zip((row.id for row in corpus), groups, strict=True))
    for collection in collisions.values():
        assert all(len({mapping[id_] for id_ in cluster}) == 1 for cluster in collection)
    with pytest.raises(ValueError, match="Duplicate schema pair"):
        audit([corpus[0], corpus[0].model_copy(update={"id": "new-id"})])
    for row in corpus:
        assert row.provenance.kind == "synthetic"
        assert assess(parse(row.before_sql), parse(row.after_sql)).features == row.features
    for updates in (
        {"label": "unknown"}, {"rationale": ""}, {"provenance": {"kind": "expert_reviewed", "reference": "ref"}},
        {"features": {"schema_version": "migration-features.v1"}}, {"provenance": {"kind": "production", "reference": "ref"}},
    ):
        with pytest.raises(ValidationError):
            Example.model_validate(corpus[0].model_dump() | updates)


def test_grouped_manifest_and_classification_metrics(corpus):
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    from app.ml.protocol import errors, measurements, partitions, select_candidate

    groups, _ = audit(corpus)
    y = np.asarray([CLASSES.index(row.label) for row in corpus])
    parts = partitions(y, groups)
    manifest = json.loads((ROOT / "docs/ml/evaluation/split.json").read_text(encoding="utf-8"))
    partitions_ = []
    for name, indices in zip(("training", "validation", "test"), parts, strict=True):
        assert [corpus[idx].id for idx in indices] == manifest["splits"][name]["ids"]
        assert set(y[indices]) == {0, 1, 2}
        partitions_.append({groups[idx] for idx in indices})
    assert all(not (first & second) for first, second in ((partitions_[0], partitions_[1]),
                                                         (partitions_[0], partitions_[2]), (partitions_[1], partitions_[2])))
    actual = np.asarray([0, 1, 2, 0])
    chance = measurements(actual, np.full((4, 3), 1 / 3))
    perfect = measurements(actual, np.eye(3)[actual])
    assert chance["confusion"] == [[2, 0, 0], [1, 0, 0], [1, 0, 0]]
    assert chance["classes"]["high"]["precision"] is None
    assert perfect["macro_f1"] == 1 and perfect["brier"] == 0
    assert select_candidate(dict.fromkeys(("dummy", "logistic", "tree", "forest", "xgboost"), chance)) == "dummy"
    assert measurements(np.array([0, 1]), np.full((2, 3), 1 / 3))["classes"]["high"]["roc_auc"] is None
    high = next(row for row in corpus if row.label == "high")
    mistake = errors([high], np.array([[.8, .1, .1]]), ["example-family"], [high.features.model_dump(exclude={"schema_version"})])
    assert mistake["high_false_negatives"] == 1 and mistake["high_false_positives"] == 0
    assert mistake["misclassified"][0]["id"] == high.id


def test_repeated_training_uses_only_training_features(corpus):
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    pytest.importorskip("shap")
    pytest.importorskip("xgboost")
    from app.ml.protocol import partitions
    from app.ml.train import candidates, pipeline

    groups, _ = audit(corpus)
    matrix = np.asarray([ordered_features(row.features) for row in corpus], dtype=float)
    labels = np.asarray([CLASSES.index(row.label) for row in corpus])
    train, validation, _ = partitions(labels, groups)
    first, second = [pipeline("logistic", candidates()["logistic"][0]).fit(matrix[train], labels[train]) for _ in range(2)]
    useful = first.named_steps["variance"].get_support()
    assert useful.sum() < len(FEATURE_NAMES)
    np.testing.assert_allclose(first.named_steps["scaler"].mean_, matrix[train][:, useful].mean(axis=0))
    assert first.predict_proba(matrix[validation]).shape == (len(validation), 3)
    np.testing.assert_array_equal(first.predict_proba(matrix[validation]), second.predict_proba(matrix[validation]))


def test_model_serialization_predictions_and_explanation(corpus, tmp_path):
    joblib = pytest.importorskip("joblib")
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    release = Registry(True)
    assert release.status().available
    info = release.status().releases[0]
    pipeline = joblib.load(RELEASE_DIR / "pipeline.joblib")["pipeline"]
    vector = corpus[2].features
    expected = pipeline.predict_proba(np.asarray([ordered_features(vector)]))[0]
    result = release.predict(vector)
    assert result == Registry(True).predict(vector)
    assert result.model_version == info.model_version
    assert set(result.scores) == set(CLASSES)
    assert list(result.scores.values()) == pytest.approx(expected)
    assert sum(result.scores.values()) == pytest.approx(1)
    assert result.predicted_class == CLASSES[expected.argmax()]
    assert all(entry.feature in FEATURE_NAMES for entry in result.contributions)
    assert result.baseline_score + sum(item.contribution for item in result.contributions) == pytest.approx(result.scores[result.predicted_class])
    corrupt = tmp_path / "pipeline.joblib"
    corrupt.write_bytes(b"not a pipeline")
    (tmp_path / "manifest.json").write_bytes((RELEASE_DIR / "manifest.json").read_bytes())
    with pytest.raises(ModelUnavailable):
        Registry(True, tmp_path).predict(vector)
    assert not Registry(False).status().available
