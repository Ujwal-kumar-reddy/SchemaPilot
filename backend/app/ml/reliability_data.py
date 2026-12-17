from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, HttpUrl, model_validator

from ..risk.changes import loss_reason, structural_changes
from ..risk.features import extract_features
from ..risk.schema import FeatureVector
from .dataset import RiskClass, Text, audit, digest, load_dataset, ordered_features, parse
from .stress_corpus import STRESS, VERSION

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs/ml"
EXTENSION = ("removed_tables", "required_defaults_removed", "known_narrowings", "added_constraints",
             "removed_constraints", "added_indexes", "distinct_fk_source_tables")


class StressCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Text
    family: Text
    dataset_version: Literal["pg17-migration-stress.v1"]
    before_sql: Text
    after_sql: Text
    features: FeatureVector
    label: RiskClass | None
    scenario: Text
    rationale: Text
    label_provenance: Literal["project_authored", "unresolved"]
    source_kind: Literal["public_guidance_adaptation", "authored_fixture"]
    source_url: HttpUrl | None

    @model_validator(mode="after")
    def validate_provenance(self):
        if (self.label is None) != (self.label_provenance == "unresolved"):
            raise ValueError("Unresolved cases cannot have a class label")
        if (self.source_url is not None) != (self.source_kind == "public_guidance_adaptation"):
            raise ValueError("Public-guidance adaptations require an evidence URL")
        return self


def stress_examples():
    for id_, family, url, label, before, after, context, rationale in STRESS:
        yield StressCase(id=id_, family=family, source_url=url,
                         source_kind="public_guidance_adaptation" if url else "authored_fixture",
                         label_provenance="project_authored" if label else "unresolved",
                         dataset_version=VERSION, label=label, before_sql=before, after_sql=after,
                         scenario=context, rationale=rationale, features=extract_features(parse(before), parse(after)))


def extended_features(example):
    changes = structural_changes(parse(example.before_sql), parse(example.after_sql))
    measurements = [
        sum(item.kind == "table" and item.operation == "removed" for item in changes),
        sum(item.removed_default and item.after["nullable"] is False for item in changes),
        sum(bool(loss_reason(*item.types)) for item in changes if item.type_changed),
        sum(item.kind == "constraint" and item.operation == "added" for item in changes),
        sum(item.kind == "constraint" and item.operation == "removed" for item in changes),
        sum(item.kind == "index" and item.operation == "added" for item in changes),
        len({item.table_id for item in changes if item.constraint == "foreign_key"}),
    ]
    return ordered_features(example.features) + measurements


def partition_inputs(legacy, stress, split):
    combined = [*legacy, *stress]
    group_names, collisions = audit(combined)
    by_id = dict(zip((row.id for row in combined), group_names, strict=True))
    partitions = {name: set(split[name]["ids"]) for name in ("training", "validation", "test")}
    legacy_groups = {by_id[item.id] for item in legacy}
    if (set.union(*partitions.values()) != {item.id for item in legacy}
            or sum(map(len, partitions.values())) != len(legacy)):
        raise ValueError("Invalid legacy split")
    for name, ids in partitions.items():
        if {by_id[id_] for id_ in ids} & {by_id[id_] for other, items in partitions.items() if other != name for id_ in items}:
            raise ValueError("New links bridge two legacy partitions")
    eligible = [row.id for row in stress if row.label is not None and by_id[row.id] not in legacy_groups]
    return {
        "version": VERSION, "cohort_sha256": digest([row.model_dump(mode="json") for row in stress]),
        "training": sorted(partitions["training"]), "validation": sorted(partitions["validation"]),
        "retired_holdout": sorted(partitions["test"]), "new_holdout": eligible, "groups": by_id,
        "quarantined": [row.id for row in stress if row.label is not None and by_id[row.id] in legacy_groups],
        "unresolved": [row.id for row in stress if row.label is None],
        "collisions": collisions, "stress_sources": dict(Counter(row.source_kind for row in stress)),
    }


def legacy_inputs():
    import json

    legacy = load_dataset(DOCS / "dataset/pg17-authored-scenarios.v1.jsonl")
    split = json.loads((DOCS / "evaluation/split.json").read_text(encoding="utf-8"))["splits"]
    return legacy, split
