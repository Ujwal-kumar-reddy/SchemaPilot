from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from ..intelligence.schema import Finding
from ..risk.schema import RiskFinding

Status = Literal["draft", "generated", "under_review", "validated", "approved", "exported", "rejected"]
SQLText = Annotated[str, StringConstraints(max_length=65_536)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateDraft(StrictRequest):
    analysis_id: UUID


class EditDraft(StrictRequest):
    current_version: int = Field(strict=True, ge=1)
    sql: SQLText
    reviewed_rollback: SQLText | None = None
    rollback_reviewed: StrictBool = False


class VersionRequest(StrictRequest):
    version: int = Field(strict=True, ge=1)


class ReviewRequest(VersionRequest):
    status: Literal["under_review", "approved", "rejected"]


class SandboxRequest(VersionRequest):
    approved: StrictBool
    review_digest: Digest
    check_rollback: StrictBool = False


class ValidationFinding(BaseModel):
    rule_id: str
    severity: Literal["error", "warning", "info"]
    statement: str | None = None
    object_name: str | None = None
    evidence: str
    recommendation: str


class Check(BaseModel):
    id: str
    kind: Literal["table", "column", "constraint", "index", "compatibility", "schema"]
    object_name: str
    expectation: str
    relation: str | None = None
    member: str | None = None
    expected_present: bool | None = None
    result: Literal["not_run", "passed", "failed"] = "not_run"


class ValidationReport(BaseModel):
    status: Literal["passed", "failed"]
    syntax: Literal["accepted_subset", "rejected"]
    statements: int
    review_digest: Digest
    compiled_sql: str = ""
    compiled_rollback: str | None = None
    findings: list[ValidationFinding]
    tests: list[Check]


class SandboxReport(BaseModel):
    status: Literal["passed", "failed", "unavailable", "cleanup_failed"]
    executed: bool = False
    target_matches: bool | None = None
    rollback: Literal["not_run", "passed", "failed"] = "not_run"
    cleaned_up: bool | None = None
    tests: list[Check]
    findings: list[ValidationFinding]


class DraftVersion(BaseModel):
    version: int
    status: Status
    sql: str
    reviewed_rollback: str | None
    created_at: datetime
    review_digest: Digest
    validation: ValidationReport | None
    sandbox: SandboxReport | None


class DraftEvent(BaseModel):
    version: int
    action: str
    status: Status
    created_at: datetime


class DraftSummary(BaseModel):
    id: UUID
    analysis_id: UUID
    status: Status
    current_version: int
    created_at: datetime


class DraftDetail(DraftSummary):
    generated_sql: str
    generated_rollback: str | None
    generation_notes: list[str]
    rollback_limitations: list[str]
    baseline_sql: str | None
    target_sql: str | None
    version: DraftVersion
    versions: list[int]
    events: list[DraftEvent]
    changes: list[Finding]
    risks: list[RiskFinding]
    sandbox_available: bool
