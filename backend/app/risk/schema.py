from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..intelligence.schema import Source

Severity = Literal["critical", "high", "medium", "low", "informational"]
Category = Literal["destructive", "compatibility", "integrity", "performance", "backward_compatibility"]
Side = Literal["before", "after"]
Count = Annotated[int, Field(strict=True, ge=0, le=100000)]
Indicator = Annotated[int, Field(strict=True, ge=0, le=1)]
SEVERITIES: tuple[Severity, ...] = ("critical", "high", "medium", "low", "informational")
FEATURE_VERSION = "migration-features.v1"
ENGINE_VERSION = "postgres-rules.v1"


class Subject(BaseModel):
    kind: Literal["table", "column", "constraint", "index", "relationship"]
    id: str
    name: str
    table_id: str
    side: Side


class DependencyPath(BaseModel):
    kind: Literal["foreign_key", "orm"]
    side: Side
    tables: list[Subject]
    columns: list[Subject] = Field(default_factory=list)
    relationship_ids: list[str]
    sources: list[Source]


class Evidence(BaseModel):
    comparison_ids: list[str]
    before: dict | None = None
    after: dict | None = None
    sources: list[Source]
    paths: list[DependencyPath] = Field(default_factory=list)
    paths_omitted: Count = 0
    related: list[Subject] = Field(default_factory=list)
    related_omitted: Count = 0


class RiskFinding(BaseModel):
    id: str
    rule_id: str
    rule_name: str
    category: Category
    severity: Severity
    certainty: Literal["observed", "conditional"]
    description: str
    mitigation: str
    trigger: str
    required_evidence: str
    subject: Subject
    evidence: Evidence


class Coverage(BaseModel):
    before_blocking_diagnostics: Count
    after_blocking_diagnostics: Count
    before_graph_issues: Count
    after_graph_issues: Count
    limitations: list[str]


class SeverityCounts(BaseModel):
    critical: Count = 0
    high: Count = 0
    medium: Count = 0
    low: Count = 0
    informational: Count = 0


class RiskSummary(BaseModel):
    assessment: Severity | Literal["no_rules_triggered"]
    total_findings: Count
    severity_counts: SeverityCounts
    affected_tables: list[Subject]
    affected_constraints: list[Subject]
    affected_indexes: list[Subject]
    critical_finding_ids: list[str]
    recommended_actions: list[str]
    coverage: Coverage


class FeatureVector(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["migration-features.v1"] = FEATURE_VERSION
    affected_tables: Count
    removed_columns: Count
    modified_columns: Count
    added_columns: Count
    removed_indexes: Count
    modified_constraints: Count
    affected_foreign_keys: Count
    dependent_objects: Count
    destructive_operations: Count
    known_type_changes: Count
    unresolved_type_comparisons: Count
    tightened_nullability: Count
    unresolved_nullability_comparisons: Count
    removed_defaults: Count
    required_columns_added: Count
    contains_type_conversion: Indicator
    contains_nullability_change: Indicator
    backward_compatibility_signals: Count
    structural_operations: Count
    dependency_hops: Count


class Assessment(BaseModel):
    summary: RiskSummary
    findings: list[RiskFinding]
    features: FeatureVector


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: UUID
    after: UUID


class SnapshotLabel(BaseModel):
    id: UUID
    repository_id: UUID
    repository_name: str
    label: str


class AnalysisOverview(BaseModel):
    id: UUID
    before: SnapshotLabel
    after: SnapshotLabel
    engine_version: str
    created_at: datetime
    assessment: Severity | Literal["no_rules_triggered"]
    total_findings: Count


class AnalysisDetails(AnalysisOverview):
    summary: RiskSummary
    features: FeatureVector


class AnalysisPage(BaseModel):
    items: list[AnalysisOverview]
    next_offset: int | None


class FindingPage(BaseModel):
    items: list[RiskFinding]
    total: Count
    next_offset: int | None


class ExportReport(BaseModel):
    format: Literal["schemapilot.migration-risk.v1"] = "schemapilot.migration-risk.v1"
    analysis: AnalysisDetails
    findings: list[RiskFinding]
