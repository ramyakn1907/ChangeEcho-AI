"""Pydantic v2 schemas for the Test Strategy Agent."""

from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field


class TestType(str, enum.Enum):
    """Supported test recommendation categories."""

    UNIT = "UNIT"
    INTEGRATION = "INTEGRATION"
    REGRESSION = "REGRESSION"
    API = "API"
    DATABASE = "DATABASE"
    CONTRACT = "CONTRACT"
    SECURITY = "SECURITY"
    PERFORMANCE = "PERFORMANCE"
    END_TO_END = "END_TO_END"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class TestPriority(str, enum.Enum):
    """Testing priority tiers (distinct from probability of failure)."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class CoverageGapStatus(str, enum.Enum):
    """Classification of coverage gap certainty."""

    CONFIRMED_GAP = "confirmed_coverage_gap"
    POTENTIAL_GAP = "potential_coverage_gap"
    UNKNOWN_COVERAGE = "unknown_coverage_status"


class TestStrategyInput(BaseModel):
    """Validated task input for TestStrategyAgent."""

    analysis_id: int = Field(..., ge=1)
    include_scenarios: bool = True
    include_coverage_gaps: bool = True
    max_recommendations: int = Field(default=50, ge=1, le=200)


class TestEvidenceReference(BaseModel):
    """Traceable reference to an existing analysis artifact."""

    reference_id: str
    source_type: str  # changed_file | changed_symbol | impact_finding | evidence_record | risk_finding
    file_path: Optional[str] = None
    description: str = ""


class TestScenario(BaseModel):
    """Concrete, evidence-grounded test scenario or manual investigation scenario."""

    scenario_title: str
    objective: str
    preconditions: list[str] = Field(default_factory=list)
    test_steps: list[str] = Field(default_factory=list)
    expected_result: str
    related_changed_component: str
    supporting_evidence: list[str] = Field(default_factory=list)
    is_manual_investigation: bool = False


class TestRecommendation(BaseModel):
    """Prioritized test recommendation backed by repository evidence."""

    recommendation_id: str
    title: str
    description: str
    test_type: TestType
    priority: TestPriority
    priority_score: float = Field(ge=0.0, le=100.0)
    priority_explanation: str
    affected_files: list[str] = Field(default_factory=list)
    affected_symbols: list[str] = Field(default_factory=list)
    related_impact_finding_ids: list[int] = Field(default_factory=list)
    related_risk_item_ids: list[str] = Field(default_factory=list)
    dependency_paths: list[list[str]] = Field(default_factory=list)
    test_scenarios: list[TestScenario] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    reason_for_recommendation: str
    expected_validation_outcome: str
    human_review_required: bool = False


class TestCoverageGap(BaseModel):
    """Identified or potential testing coverage gap."""

    gap_id: str
    component: str
    file_path: Optional[str] = None
    gap_status: CoverageGapStatus
    description: str
    evidence_references: list[str] = Field(default_factory=list)
    recommended_action: str


class TestStrategySummary(BaseModel):
    """Aggregate summary of the generated test strategy."""

    total_recommendations: int = 0
    recommendations_by_priority: dict[str, int] = Field(default_factory=dict)
    recommendations_by_type: dict[str, int] = Field(default_factory=dict)
    total_scenarios: int = 0
    total_coverage_gaps: int = 0
    human_review_required_count: int = 0
    prioritization_formula: str = (
        "priority_score = clamp(0, 100, impact_score * 0.45 + risk_score * 0.30 + "
        "distance_weight + evidence_confidence * 0.15), where distance_weight = 10.0 for "
        "direct (distance <= 1) or max(2.0, 10.0 / distance) for transitive."
    )


class TestStrategyOutput(BaseModel):
    """Complete structured output produced by TestStrategyAgent."""

    executive_summary: str
    analysis_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    strategy_summary: TestStrategySummary = Field(default_factory=TestStrategySummary)
    recommendations: list[TestRecommendation] = Field(default_factory=list)
    coverage_gaps: list[TestCoverageGap] = Field(default_factory=list)
    evidence_references: list[TestEvidenceReference] = Field(default_factory=list)
    confidence_assessment: float = Field(default=0.0, ge=0.0, le=100.0)
    limitations: list[str] = Field(default_factory=list)


class TestStrategyRetrievalResponse(BaseModel):
    """Paginated & filtered API response for GET /api/v1/analyses/{analysis_id}/test-strategy."""

    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    model_used: Optional[str] = None
    confidence_score: float
    analysis_mode: str
    strategy_summary: TestStrategySummary
    total_recommendations: int
    filtered_recommendations: int
    recommendations: list[TestRecommendation] = Field(default_factory=list)
    coverage_gaps: list[TestCoverageGap] = Field(default_factory=list)
