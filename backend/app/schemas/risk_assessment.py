"""Pydantic v2 schemas for the Risk Assessment Agent."""

from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field

from app.db.models import ImpactLevel


class RiskCategory(str, enum.Enum):
    """Supported risk categories for software change assessment."""

    REGRESSION = "REGRESSION"
    DEPENDENCY = "DEPENDENCY"
    DATA_INTEGRITY = "DATA_INTEGRITY"
    SECURITY = "SECURITY"
    PERFORMANCE = "PERFORMANCE"
    INTEGRATION = "INTEGRATION"
    TEST_COVERAGE = "TEST_COVERAGE"
    EVIDENCE_QUALITY = "EVIDENCE_QUALITY"
    RELEASE_READINESS = "RELEASE_READINESS"


class RiskConfidence(str, enum.Enum):
    """Qualitative confidence tier paired with numeric confidence score."""

    HIGH = "high"
    MODERATE = "moderate"
    LOW = "low"
    INSUFFICIENT = "insufficient"


class RiskAssessmentInput(BaseModel):
    """Validated task input for RiskAssessmentAgent."""

    analysis_id: int = Field(..., ge=1)
    include_mitigations: bool = True
    include_release_summary: bool = True
    require_human_review_threshold: float = Field(default=60.0, ge=0.0, le=100.0)


class RiskEvidenceReference(BaseModel):
    """Traceable reference to an existing analysis artifact."""

    reference_id: str
    source_type: str  # changed_file | changed_symbol | impact_finding | evidence_record | graph_node | risk_finding
    file_path: Optional[str] = None
    description: str = ""


class RiskMitigation(BaseModel):
    """Actionable mitigation recommendation grounded in observed risk factors."""

    action: str
    priority: str = "medium"  # high | medium | low
    target_component: Optional[str] = None
    rationale: str = ""


class RiskItem(BaseModel):
    """Single consolidated, evidence-grounded risk concern."""

    risk_id: str
    title: str
    description: str
    risk_category: RiskCategory
    severity: ImpactLevel
    confidence: RiskConfidence
    confidence_score: float = Field(ge=0.0, le=100.0)
    affected_files: list[str] = Field(default_factory=list)
    affected_symbols: list[str] = Field(default_factory=list)
    related_impact_finding_ids: list[int] = Field(default_factory=list)
    related_dependency_paths: list[list[str]] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    potential_consequences: list[str] = Field(default_factory=list)
    recommended_mitigations: list[RiskMitigation] = Field(default_factory=list)
    human_review_required: bool = False
    traceable_explanation: str = ""


class RiskAssessmentSummary(BaseModel):
    """Release-readiness summary separating measured metrics from recommendations."""

    overall_risk_level: ImpactLevel
    existing_average_risk_score: float = Field(default=0.0, ge=0.0, le=100.0)
    existing_highest_risk_score: float = Field(default=0.0, ge=0.0, le=100.0)
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    informational_count: int = 0
    high_confidence_concerns_count: int = 0
    low_confidence_concerns_count: int = 0
    unresolved_dependencies_count: int = 0
    required_mitigations: list[str] = Field(default_factory=list)
    human_review_recommendations: list[str] = Field(default_factory=list)
    release_blockers: list[str] = Field(default_factory=list)
    release_readiness_note: str = ""


class RiskAssessmentOutput(BaseModel):
    """Complete structured output produced by RiskAssessmentAgent."""

    executive_summary: str
    analysis_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    risk_items: list[RiskItem] = Field(default_factory=list)
    evidence_references: list[RiskEvidenceReference] = Field(default_factory=list)
    release_readiness: RiskAssessmentSummary
    confidence_assessment: float = Field(default=0.0, ge=0.0, le=100.0)
    limitations: list[str] = Field(default_factory=list)


class RiskAssessmentRetrievalResponse(BaseModel):
    """Paginated & filtered API response for GET /api/v1/analyses/{analysis_id}/risk-assessment."""

    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    model_used: Optional[str] = None
    confidence_score: float
    total_risk_items: int
    filtered_risk_items: int
    output: RiskAssessmentOutput
