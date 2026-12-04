"""Pydantic v2 schemas for the Test Case Generation Agent."""

from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.test_strategy import TestPriority, TestType


class TestCaseCategory(str, enum.Enum):
    """Supported generated test case categories."""

    POSITIVE = "POSITIVE"
    NEGATIVE = "NEGATIVE"
    BOUNDARY = "BOUNDARY"
    REGRESSION = "REGRESSION"
    INTEGRATION = "INTEGRATION"
    API = "API"
    DATABASE = "DATABASE"
    SECURITY = "SECURITY"
    MANUAL_INVESTIGATION = "MANUAL_INVESTIGATION"


class TestCaseStatus(str, enum.Enum):
    """Validation and review lifecycle status of a generated test case."""

    DRAFT = "draft"
    VALIDATED = "validated"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"


class TestCaseGenerationInput(BaseModel):
    """Validated task input for TestCaseGenerationAgent."""

    analysis_id: int = Field(..., ge=1)
    include_negative_cases: bool = True
    include_boundary_cases: bool = True
    max_test_cases: int = Field(default=60, ge=1, le=200)


class TestPrecondition(BaseModel):
    """Precondition required before executing a test case."""

    description: str = Field(..., min_length=1)


class TestDataRequirement(BaseModel):
    """Input data requirement for executing a test case."""

    name: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    constraints: Optional[str] = None


class TestStep(BaseModel):
    """Single ordered step inside a generated test case."""

    step_number: int = Field(..., ge=1)
    action: str = Field(..., min_length=1)
    expected_observation: Optional[str] = None


class TestExpectedResult(BaseModel):
    """Measurable expected outcome of a test case."""

    description: str = Field(..., min_length=1)
    assertion_target: Optional[str] = None


class TestCaseEvidenceReference(BaseModel):
    """Traceable reference to an existing analysis artifact."""

    reference_id: str
    source_type: str  # test_recommendation | changed_file | changed_symbol | impact_finding | risk_item | evidence_record
    file_path: Optional[str] = None
    description: str = ""


class GeneratedTestCase(BaseModel):
    """Detailed, reviewable test case generated from test strategy recommendations."""

    test_case_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=1)
    test_category: TestCaseCategory
    test_type: TestType
    priority: TestPriority
    status: TestCaseStatus = TestCaseStatus.VALIDATED
    preconditions: list[TestPrecondition] = Field(..., min_length=1)
    test_data_requirements: list[TestDataRequirement] = Field(default_factory=list)
    test_steps: list[TestStep] = Field(..., min_length=1)
    expected_results: list[TestExpectedResult] = Field(..., min_length=1)
    related_files: list[str] = Field(default_factory=list)
    related_symbols: list[str] = Field(default_factory=list)
    related_recommendation_ids: list[str] = Field(default_factory=list)
    related_impact_finding_ids: list[int] = Field(default_factory=list)
    related_risk_item_ids: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False
    generation_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    human_review_required: bool = False


class TestCaseGenerationSummary(BaseModel):
    """Aggregate summary of generated test cases."""

    total_test_cases: int = 0
    cases_by_category: dict[str, int] = Field(default_factory=dict)
    cases_by_priority: dict[str, int] = Field(default_factory=dict)
    human_review_required_count: int = 0
    insufficient_evidence_count: int = 0
    rejected_or_downgraded_count: int = 0


class TestCaseGenerationOutput(BaseModel):
    """Complete structured output produced by TestCaseGenerationAgent."""

    executive_summary: str
    generation_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    summary: TestCaseGenerationSummary = Field(default_factory=TestCaseGenerationSummary)
    test_cases: list[GeneratedTestCase] = Field(default_factory=list)
    evidence_references: list[TestCaseEvidenceReference] = Field(default_factory=list)
    confidence_assessment: float = Field(default=0.0, ge=0.0, le=100.0)
    limitations: list[str] = Field(default_factory=list)


class GeneratedTestCasesRetrievalResponse(BaseModel):
    """Paginated & filtered API response for GET /api/v1/analyses/{analysis_id}/generated-test-cases."""

    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    model_used: Optional[str] = None
    confidence_score: float
    generation_mode: str
    summary: TestCaseGenerationSummary
    total_test_cases: int
    filtered_test_cases: int
    test_cases: list[GeneratedTestCase] = Field(default_factory=list)
