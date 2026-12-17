import hashlib
import importlib.metadata
import io
import json
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..risk.schema import FEATURE_VERSION, FeatureVector
from .dataset import CLASSES, FEATURE_NAMES, RiskClass, ordered_features

RELEASE_DIR = Path(__file__).with_name("artifacts")
PRIMARY_ASSESSMENT = (
    "Use deterministic findings as the primary assessment. This experimental classifier "
    "has insufficient evidence for reliably detecting high-risk migrations."
)


class ReleaseInfo(BaseModel):
    model_version: str
    dataset_version: str
    feature_schema: Literal["migration-features.v1"]
    trained_at: str
    status: Literal["experimental"]
    selected: str
    configuration: dict
    selection_rationale: str
    models: dict
    importance: list[dict]
    limitations: list[str]
    provenance: dict[str, int]
    class_distribution: dict[str, int]


class RegistryStatus(BaseModel):
    available: bool
    releases: list[ReleaseInfo]
    message: str


class Contribution(BaseModel):
    feature: str
    value: int
    contribution: float


class Prediction(BaseModel):
    status: Literal["experimental"] = "experimental"
    model_version: str
    feature_schema: Literal["migration-features.v1"]
    dataset_version: str
    predicted_class: RiskClass
    score_kind: Literal["uncalibrated_scenario_score"] = "uncalibrated_scenario_score"
    scores: dict[RiskClass, float]
    explanation_method: Literal["interventional_permutation_shapley"] = "interventional_permutation_shapley"
    baseline_score: float
    contributions: list[Contribution]
    outside_training_range: list[str]
    limitations: list[str]


class ModelUnavailable(Exception):
    pass


def read_manifest(directory):
    raw = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    info = ReleaseInfo.model_validate(raw)
    return raw, info.model_copy(update={"limitations": [*info.limitations, PRIMARY_ASSESSMENT]})


class Registry:
    """Only the application release directory can supply an inference artifact."""

    def __init__(self, enabled: bool, directory: Path = RELEASE_DIR):
        self.enabled = enabled
        self.directory = directory

    @cached_property
    def _release(self):
        try:
            raw, info = read_manifest(self.directory)
        except (OSError, ValueError, KeyError, TypeError):
            return None, None, "No compatible ML release is installed."
        if not self.enabled:
            return info, None, "Experimental inference is disabled for this deployment."
        try:
            from .approved import APPROVED

            pin = APPROVED.get(info.model_version)
            if not pin or pin != raw["artifact_sha256"]:
                raise ValueError("Release is absent from the code-owned allowlist")
            for name in ("numpy", "scipy", "scikit-learn", "joblib", *(("xgboost",) if info.selected == "xgboost" else ())):
                try:
                    installed = importlib.metadata.version(name)
                except importlib.metadata.PackageNotFoundError:
                    if name != "xgboost":
                        raise
                    installed = importlib.metadata.version("xgboost-cpu")
                if installed != raw["dependencies"][name]:
                    raise ValueError("Model runtime version mismatch")
            artifact = self.directory / "pipeline.joblib"
            if artifact.stat().st_size > 32 * 1024 * 1024:
                raise ValueError("Artifact exceeds bound")
            payload = artifact.read_bytes()
            if hashlib.sha256(payload).hexdigest() != pin:
                raise ValueError("Artifact checksum mismatch")
            import joblib

            state = joblib.load(io.BytesIO(payload))
            if (list(state["pipeline"].classes_) != [0, 1, 2] or state["pipeline"].n_features_in_ != len(FEATURE_NAMES)
                    or state["reference"].ndim != 2 or state["reference"].shape[1] != len(FEATURE_NAMES)):
                raise ValueError("Model shape mismatch")
        except Exception:
            # Keep Phase 5 available and avoid disclosing local paths and load errors.
            return info, None, "The experimental model artifact or its compatible runtime is unavailable."
        return info, state, "Experimental model available for synthetic scenario review."

    def status(self):
        info, state, message = self._release
        return RegistryStatus(available=state is not None, releases=[info] if info else [], message=message)

    def predict(self, vector: FeatureVector):
        info, state, message = self._release
        if state is None or info is None or vector.schema_version != FEATURE_VERSION:
            raise ModelUnavailable(message)
        import numpy as np

        from .explain import permutation_contributions

        matrix = np.asarray(ordered_features(vector), dtype=np.float64)
        model, reference = state["pipeline"], state["reference"]
        scores = model.predict_proba(matrix[None, :])[0]
        target = int(scores.argmax())
        base, contributions = permutation_contributions(model, reference, matrix, target, 921)
        outside = (matrix < reference.min(axis=0)) | (matrix > reference.max(axis=0))
        return Prediction(
            model_version=info.model_version, dataset_version=info.dataset_version, feature_schema=FEATURE_VERSION,
            predicted_class=CLASSES[target], scores=dict(zip(CLASSES, map(float, scores), strict=True)),
            baseline_score=base,
            contributions=sorted([Contribution(feature=feature, value=int(value), contribution=float(score))
                                  for feature, value, score in zip(FEATURE_NAMES, matrix, contributions, strict=True)
                                  if abs(score) > 1e-12], key=lambda entry: (-abs(entry.contribution), entry.feature)),
            outside_training_range=[feature for feature, flag in zip(FEATURE_NAMES, outside, strict=True) if flag],
            limitations=info.limitations,
        )
