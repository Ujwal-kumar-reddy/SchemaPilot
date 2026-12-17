from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictBool, StringConstraints, model_validator

CONSENT_VERSION = "investigation-disclosure.v1"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=650)]
Ref = Annotated[str, StringConstraints(pattern=r"^[FCDS][1-9][0-9]{0,2}$")]
FindingID = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Reason = Literal["clarity", "validation_detail", "rollout_sequence"]
MigrationFocus = Literal["sql_review", "rollback_limits", "test_scenarios"]


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: StrictBool
    consent_version: Literal["investigation-disclosure.v1"]
    finding_id: FindingID | None = None
    regenerate_from: UUID | None = None
    reason: Reason | None = None
    draft_id: UUID | None = None
    draft_version: Annotated[int, Field(strict=True, ge=1, le=30)] | None = None
    migration_focus: MigrationFocus | None = None

    @model_validator(mode="after")
    def validate_regeneration(self):
        if (self.regenerate_from is None) != (self.reason is None):
            raise ValueError("A regeneration requires the previous report and a reason")
        supplied = (self.draft_id is not None, self.draft_version is not None, self.migration_focus is not None)
        if any(supplied) and (not all(supplied) or self.finding_id is not None):
            raise ValueError("Migration investigation requires a specific draft, version and focus")
        return self


class GroundedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Text
    evidence: list[Ref] = Field(min_length=1, max_length=5)


class GeneratedInvestigation(BaseModel):
    """Only interpretations and a selection of existing reference IDs are generated."""
    model_config = ConfigDict(extra="forbid")
    summary: GroundedItem
    confirmed_findings: list[Ref] = Field(min_length=1, max_length=16)
    potential_impacts: list[GroundedItem] = Field(max_length=6)
    recommendations: list[GroundedItem] = Field(min_length=1, max_length=6)
    migration_considerations: list[GroundedItem] = Field(min_length=1, max_length=6)
    validation_steps: list[GroundedItem] = Field(min_length=1, max_length=6)
    missing_information: list[Text] = Field(max_length=5)
    limitations: list[Text] = Field(max_length=5)


class Citation(BaseModel):
    id: Ref
    title: str
    url: HttpUrl
    version: str
    excerpt: str
    relevance: float
    verified_on: str


class LocalEvidence(BaseModel):
    id: Ref
    description: str
    finding_id: str | None = None
    object_name: str | None = None
    severity: str | None = None
    source_locations: list[str] = Field(default_factory=list)


class ValidationQuery(BaseModel):
    purpose: str
    template: str


class InvestigationReport(BaseModel):
    id: UUID
    analysis_id: UUID
    finding_id: str | None
    created_at: datetime
    provider: Literal["groq"] = "groq"
    model: str
    consent_version: str
    regenerate_from: UUID | None
    reason: Reason | None
    draft_id: UUID | None = None
    draft_version: int | None = None
    migration_focus: MigrationFocus | None = None
    summary: GroundedItem
    confirmed_findings: list[LocalEvidence]
    potential_impacts: list[GroundedItem]
    supporting_evidence: list[LocalEvidence]
    recommendations: list[GroundedItem]
    migration_considerations: list[GroundedItem]
    validation_steps: list[GroundedItem]
    validation_queries: list[ValidationQuery] = Field(default_factory=list)
    missing_information: list[str]
    retrieved_sources: list[Citation]
    limitations: list[str]


class InvestigationSummary(BaseModel):
    id: UUID
    created_at: datetime
    finding_id: str | None
    model: str
    draft_id: UUID | None = None
    draft_version: int | None = None
    status: Literal["completed", "failed"] = "completed"


class ProviderStatus(BaseModel):
    provider: Literal["groq"] = "groq"
    configuration: Literal["unconfigured", "configured"]
    availability: Literal[
        "unverified", "available", "unavailable", "invalid_credentials", "rate_limited", "model_unavailable",
        "permission_denied", "network_error", "timeout", "invalid_response", "request_rejected",
    ]
    model: str | None
