import hashlib
import json

import pytest
from pydantic import ValidationError

from app.ml.dataset import ordered_features
from app.ml.reliability_data import DOCS, EXTENSION, StressCase, extended_features, legacy_inputs, partition_inputs, stress_examples


def test_stress_provenance_and_untouched_connected_groups():
    legacy, split = legacy_inputs()
    stress = list(stress_examples())
    partition = partition_inputs(legacy, stress, split)
    protected = set(partition["training"] + partition["validation"] + partition["retired_holdout"])
    held = set(partition["new_holdout"])
    assert held and not (protected & held)
    assert {partition["groups"][id_] for id_ in protected}.isdisjoint(partition["groups"][id_] for id_ in held)
    assert {row.label for row in stress if row.id in held} == {"low", "medium", "high"}
    assert all(row.label is None for row in stress if row.id in partition["unresolved"])
    assert {row.source_kind for row in stress} == {"authored_fixture", "public_guidance_adaptation"}
    assert all(row.label_provenance != "expert_reviewed" for row in stress)
    adapted = next(row for row in stress if row.source_url)
    with pytest.raises(ValidationError, match="require an evidence URL"):
        StressCase.model_validate(adapted.model_dump() | {"source_url": None})
    with pytest.raises(ValidationError, match="cannot have a class label"):
        StressCase.model_validate(adapted.model_dump() | {"label_provenance": "unresolved"})


def test_connected_stress_example_is_quarantined_even_with_a_different_family():
    from app.risk.features import extract_features
    from app.ml.reliability_data import parse

    legacy, split = legacy_inputs()
    old = next(row for row in legacy if row.id == "profile-field")
    stress = list(stress_examples())
    before = old.before_sql.replace("members", "subscribers_research")
    after = old.after_sql.replace("members", "subscribers_research")
    new = stress[0].model_copy(update={
        "id": "quarantine-control", "family": "unrelated-label",
        "before_sql": before, "after_sql": after, "features": extract_features(parse(before), parse(after)),
    })
    partition = partition_inputs(legacy, [*stress, new], split)
    assert new.id in partition["quarantined"]
    assert new.id not in partition["new_holdout"]


def test_research_features_add_distinctions_and_preserve_the_v1_prefix():
    legacy, _ = legacy_inputs()
    by_id = {row.id: row for row in legacy}
    checks = {"drop-order-data": "removed_tables", "retire-live-default": "required_defaults_removed",
              "incompatible-bundle": "known_narrowings"}
    for id_, feature in checks.items():
        row = by_id[id_]
        current = ordered_features(row.features)
        expanded = extended_features(row)
        assert expanded[:len(current)] == current
        assert expanded[len(current) + EXTENSION.index(feature)] > 0


def test_group_weights_and_score_based_high_review():
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    pytest.importorskip("shap")
    pytest.importorskip("xgboost")
    from app.ml.reliability import assess, decode, group_weights, threshold_choice

    weights = group_weights(["a", "a", "a", "b", "c", "c"])
    assert sum(weights[:3]) == weights[3] == sum(weights[4:]) == 2
    y = np.asarray([0, 1, 2, 2])
    scores = np.asarray([[.7, .2, .1], [.2, .7, .1], [.36, .33, .31], [.31, .38, .31]])
    threshold = threshold_choice(y, scores)
    assert threshold is not None
    assert list(decode(scores, threshold)) == [0, 1, 2, 2]
    assert assess(y, scores, threshold)["brier"] == assess(y, scores)["brier"]
    assert assess(y, scores, threshold)["classes"]["high"]["recall"] == 1


def test_phase6_artifacts_still_match_original_release_checksums():
    from app.ml.service import RELEASE_DIR, PRIMARY_ASSESSMENT, Registry

    metadata = json.loads((DOCS / "evaluation/results.json").read_text())
    assert hashlib.sha256((DOCS / "dataset/pg17-authored-scenarios.v1.jsonl").read_bytes()).hexdigest() == metadata["dataset_sha256"]
    assert hashlib.sha256((RELEASE_DIR / "pipeline.joblib").read_bytes()).hexdigest() == metadata["artifact_sha256"]
    assert (RELEASE_DIR / "manifest.json").read_bytes() == (DOCS / "evaluation/results.json").read_bytes()
    status = Registry(False).status()
    assert not status.available
    assert PRIMARY_ASSESSMENT in status.releases[0].limitations
