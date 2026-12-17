import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter, model_validator

from ..intelligence.compare import compare_schemas
from ..intelligence.extract import InputFile, extract_schema
from ..intelligence.schema import SchemaDocument
from ..risk.features import extract_features
from ..risk.schema import FeatureVector
from .corpus import SCENARIOS, VERSION

RiskClass = Literal["low", "medium", "high"]
CLASSES = ("low", "medium", "high")
FEATURE_NAMES = tuple(name for name in FeatureVector.model_fields if name != "schema_version")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["synthetic", "expert_reviewed", "public"]
    reference: Text
    reviewer: Text | None = None

    @model_validator(mode="after")
    def review_record(self):
        if (self.kind == "expert_reviewed") != (self.reviewer is not None):
            raise ValueError("Reviewer provenance is required only for expert-reviewed labels")
        return self


class Example(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Text
    family: Text
    dataset_version: Literal["pg17-authored-scenarios.v1"]
    before_sql: Text
    after_sql: Text
    features: FeatureVector
    label: RiskClass
    provenance: Provenance
    rationale: Text
    scenario: Text


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def parse(sql):
    document = extract_schema([InputFile(uuid5(NAMESPACE_URL, "schemapilot:ml:sql"), "schema.sql", "sql", sql.encode())])
    if not document.tables or any(item.level in {"warning", "error"} for item in document.diagnostics):
        raise ValueError("A dataset snapshot has incomplete SQL extraction")
    return document


def ordered_features(vector):
    return [getattr(vector, name) for name in FEATURE_NAMES]


def authored_examples():
    for id_, family, label, before, after, scenario, rationale in SCENARIOS:
        yield Example(id=id_, family=family, dataset_version=VERSION, before_sql=before, after_sql=after,
                      features=extract_features(parse(before), parse(after)), label=label, scenario=scenario,
                      rationale=rationale, provenance=Provenance(kind="synthetic", reference=f"corpus.py#{id_}"))


def load_dataset(path: Path):
    adapter = TypeAdapter(Example)
    with path.open(encoding="utf-8") as source:
        return [adapter.validate_json(line) for line in source if line.strip()]


def semantic(document: SchemaDocument):
    return document.model_dump(mode="json", exclude={
        "diagnostics": True, "namespaces": {"__all__": {"source"}}, "tables": {"__all__": {
            "source": True, "columns": {"__all__": {"source"}}, "constraints": {"__all__": {"source"}},
            "indexes": {"__all__": {"source"}}, "orm_relationships": {"__all__": {"source"}},
        }},
    })


def change_shape(before, after):
    signatures = []
    for finding in compare_schemas(before, after):
        if finding.object_type == "table" and finding.change == "modified":
            continue
        def shape(definition):
            if not definition:
                return None
            return {
                "type": definition.get("data_type"), "nullable": definition.get("nullable"),
                "kind": definition.get("kind"), "generated": bool(definition.get("generated")),
                "arity": len(definition.get("columns", [])), "options": definition.get("options"),
                "unique": definition.get("unique"), "has_default": definition.get("default") is not None,
                "has_expression": bool(definition.get("expression")),
            }
        signatures.append(digest([finding.object_type, finding.change, shape(finding.previous), shape(finding.current)]))
    return digest(sorted(signatures))


def audit(examples):
    if not examples or len({row.id for row in examples}) != len(examples):
        raise ValueError("Dataset must contain unique record IDs")
    exact = {}
    buckets = defaultdict(list)
    for row in examples:
        before, after = parse(row.before_sql), parse(row.after_sql)
        key = digest([semantic(before), semantic(after)])
        if key in exact:
            raise ValueError(f"Duplicate schema pair: {exact[key]} and {row.id}")
        exact[key] = row.id
        if extract_features(before, after) != row.features:
            raise ValueError(f"Stale or invalid feature vector: {row.id}")
        buckets["family", row.family].append(row.id)
        buckets["shape", change_shape(before, after)].append(row.id)
        buckets["vector", digest(ordered_features(row.features))].append(row.id)

    membership = {row.id: {row.id} for row in examples}
    for matches in buckets.values():
        merged = set().union(*(membership[id_] for id_ in matches))
        for id_ in merged:
            membership[id_] = merged
    groups = [min(membership[row.id]) for row in examples]
    collisions = {kind: [items for (bucket, _), items in buckets.items() if kind == bucket and len(items) > 1]
                  for kind in ("family", "shape", "vector")}
    return groups, collisions
