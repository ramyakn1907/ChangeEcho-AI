"""Pydantic v2 schemas for Test Prioritization & Intelligent Regression Selection."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class PriorityCategory(str, enum.Enum):
    """Normalized priority classification for regression selection."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NOT_SELECTED = "NOT_SELECTED"


class SelectionMode(str, enum.Enum):
    """Supported regression test selection strategies."""

    TARGETED = "TARGETED"
    IMPACT_BASED = "IMPACT_BASED"
    RISK_BASED = "RISK_BASED"
    FULL_REGRESSION = "FULL_REGRESSION"
    CUSTOM = "CUSTOM"


class TestSourceType(str, enum.Enum):
    """Origin of a candidate test."""

    DISCOVERED = "discovered"
    GENERATED = "generated"
    MANUAL = "manual"


class EvidenceStrengthLevel(str, enum.Enum):
    """Evidence strength supporting a test's relevance."""

    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    UNKNOWN = "unknown"


class TestPriorityReason(BaseModel):
    """Single traceable score contribution and explanation."""

    reason_code: str
    description: str
    score_delta: float
    evidence_references: list[str] = Field(default_factory=list)


class PrioritizedTest(BaseModel):
    """Candidate test with deterministic priority score and explainable provenance."""

    test_identifier: str
    test_name: str
    test_file_path: Optional[str] = None
    test_framework: str = "pytest"
    test_source: TestSourceType
    related_changed_files: list[str] = Field(default_factory=list)
    related_changed_symbols: list[str] = Field(default_factory=list)
    related_impact_findings: list[int] = Field(default_factory=list)
    related_risk_findings: list[str] = Field(default_factory=list)
    dependency_paths: list[list[str]] = Field(default_factory=list)
    dependency_distance: Optional[int] = None
    evidence_confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    evidence_strength: EvidenceStrengthLevel = EvidenceStrengthLevel.UNKNOWN
    is_direct_relationship: bool = False
    previous_execution_status: Optional[str] = None
    estimated_duration_seconds: Optional[float] = None
    priority_score: float = Field(default=0.0, ge=0.0, le=100.0)
    priority_category: PriorityCategory = PriorityCategory.NOT_SELECTED
    selection_reasons: list[TestPriorityReason] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    human_review_required: bool = True


class ExcludedTest(BaseModel):
    """Eligible test excluded by selection mode or budget constraints."""

    test_identifier: str
    test_name: str
    test_framework: str = "pytest"
    test_source: TestSourceType
    priority_score: float = 0.0
    priority_category: PriorityCategory = PriorityCategory.NOT_SELECTED
    exclusion_reason: str
    constraint_applied: str


class TestSelectionConstraints(BaseModel):
    """Execution budget and filter constraints for regression selection."""

    max_tests: Optional[int] = Field(default=None, ge=1, le=5000)
    max_estimated_duration_seconds: Optional[float] = Field(default=None, gt=0.0)
    min_priority_category: Optional[PriorityCategory] = None
    include_frameworks: list[str] = Field(default_factory=list)
    exclude_frameworks: list[str] = Field(default_factory=list)
    include_paths: list[str] = Field(default_factory=list)
    exclude_paths: list[str] = Field(default_factory=list)
    include_previously_failing: bool = True
    include_generated: bool = True
    include_manual: bool = False


class TestPriorityInput(BaseModel):
    """Validated task input for TestPrioritizationAgent."""

    analysis_id: int = Field(..., ge=1)
    selection_mode: SelectionMode = SelectionMode.IMPACT_BASED
    constraints: TestSelectionConstraints = Field(default_factory=TestSelectionConstraints)


class RegressionSelection(BaseModel):
    """Result of applying selection mode and constraints to prioritized tests."""

    selection_mode: SelectionMode
    constraints: TestSelectionConstraints
    selected_tests: list[PrioritizedTest] = Field(default_factory=list)
    excluded_tests: list[ExcludedTest] = Field(default_factory=list)
    estimated_total_duration_seconds: Optional[float] = None


class TestPrioritySummary(BaseModel):
    """Frontend-ready summary of test prioritization and regression selection."""

    total_eligible_tests: int = 0
    total_selected_tests: int = 0
    total_excluded_tests: int = 0
    tests_by_priority_category: dict[str, int] = Field(default_factory=dict)
    tests_by_framework: dict[str, int] = Field(default_factory=dict)
    tests_by_source_type: dict[str, int] = Field(default_factory=dict)
    selection_mode: SelectionMode
    selection_confidence_summary: float = Field(default=0.0, ge=0.0, le=100.0)
    estimated_execution_duration_seconds: Optional[float] = None
    tests_associated_with_changed_files: int = 0
    tests_associated_with_changed_symbols: int = 0
    tests_associated_with_high_risk: int = 0
    tests_with_unknown_relevance: int = 0
    exclusion_reasons: list[str] = Field(default_factory=list)
    human_review_required: bool = True


class RegressionPlan(BaseModel):
    """Complete structured output produced by TestPrioritizationAgent."""

    executive_summary: str
    prioritization_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    selection_mode: SelectionMode
    constraints: TestSelectionConstraints
    summary: TestPrioritySummary
    prioritized_tests: list[PrioritizedTest] = Field(default_factory=list)
    selected_tests: list[PrioritizedTest] = Field(default_factory=list)
    excluded_tests: list[ExcludedTest] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    human_review_required: bool = True
    limitations: list[str] = Field(default_factory=list)


class TestPriorityResponse(BaseModel):
    """API response for a persisted RegressionPlan."""

    plan_id: int
    analysis_id: int
    selection_mode: SelectionMode
    prioritization_mode: str
    human_review_required: bool
    summary: TestPrioritySummary
    created_at: datetime
    plan: RegressionPlan


class RegressionPlanListResponse(BaseModel):
    """Paginated list of persisted regression plans for an analysis."""

    analysis_id: int
    total: int
    items: list[TestPriorityResponse] = Field(default_factory=list)
