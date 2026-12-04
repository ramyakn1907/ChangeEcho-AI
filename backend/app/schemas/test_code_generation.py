"""Pydantic v2 schemas for the Test Code Generation Agent."""

from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field


class TestLanguage(str, enum.Enum):
    """Supported test code programming languages."""

    PYTHON = "python"


class TestFramework(str, enum.Enum):
    """Supported test frameworks."""

    PYTEST = "pytest"


class TestCodeStatus(str, enum.Enum):
    """Validation and completeness classification for generated test code."""

    GENERATED = "generated"
    NEEDS_REVIEW = "needs_review"
    TEMPLATE_INCOMPLETE = "template_incomplete"
    REJECTED_UNSAFE = "rejected_unsafe"


class TestCodeGenerationInput(BaseModel):
    """Validated task input for TestCodeGenerationAgent."""

    analysis_id: int = Field(..., ge=1)
    language: TestLanguage = TestLanguage.PYTHON
    framework: TestFramework = TestFramework.PYTEST
    max_code_artifacts: int = Field(default=40, ge=1, le=200)


class TestCodeValidationFinding(BaseModel):
    """Single syntax or static security finding on generated test code."""

    validation_status: str  # passed | syntax_error | unsafe_operation
    severity: str  # critical | high | medium | low
    line_number: Optional[int] = None
    explanation: str
    recommended_correction: str


class TestCodeValidation(BaseModel):
    """Combined syntax and static safety validation report for generated source code."""

    syntax_valid: bool
    static_safe: bool
    status: TestCodeStatus
    findings: list[TestCodeValidationFinding] = Field(default_factory=list)


class TestCodeEvidenceReference(BaseModel):
    """Traceable reference to an existing test case or analysis artifact."""

    reference_id: str
    source_type: str  # test_case | test_recommendation | changed_file | changed_symbol | impact_finding
    file_path: Optional[str] = None
    description: str = ""


class TestCodeFile(BaseModel):
    """Grouped file-level representation of generated test code."""

    file_name: str
    language: TestLanguage = TestLanguage.PYTHON
    framework: TestFramework = TestFramework.PYTEST
    test_function_names: list[str] = Field(default_factory=list)


class GeneratedTestCode(BaseModel):
    """Single generated pytest source code artifact."""

    generated_code_id: str
    test_case_id: str
    recommendation_id: Optional[str] = None
    language: TestLanguage = TestLanguage.PYTHON
    framework: TestFramework = TestFramework.PYTEST
    file_name: str
    source_code: str
    test_function_names: list[str] = Field(default_factory=list)
    imported_modules: list[str] = Field(default_factory=list)
    required_fixtures: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    syntax_validation_status: str = "valid"  # valid | invalid
    static_validation_status: str = "safe"  # safe | unsafe
    validation: TestCodeValidation
    status: TestCodeStatus = TestCodeStatus.NEEDS_REVIEW
    missing_implementation_details: list[str] = Field(default_factory=list)
    generation_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    human_review_required: bool = True


class TestCodeGenerationSummary(BaseModel):
    """Aggregate summary of generated test code artifacts."""

    total_artifacts: int = 0
    valid_count: int = 0
    template_count: int = 0
    rejected_unsafe_count: int = 0
    human_review_required_count: int = 0


class TestCodeGenerationOutput(BaseModel):
    """Complete structured output produced by TestCodeGenerationAgent."""

    executive_summary: str
    generation_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    summary: TestCodeGenerationSummary = Field(default_factory=TestCodeGenerationSummary)
    artifacts: list[GeneratedTestCode] = Field(default_factory=list)
    files: list[TestCodeFile] = Field(default_factory=list)
    evidence_references: list[TestCodeEvidenceReference] = Field(default_factory=list)
    confidence_assessment: float = Field(default=0.0, ge=0.0, le=100.0)
    limitations: list[str] = Field(default_factory=list)


class GeneratedTestCodeRetrievalResponse(BaseModel):
    """Paginated & filtered API response for GET /api/v1/analyses/{analysis_id}/generated-test-code."""

    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    model_used: Optional[str] = None
    confidence_score: float
    generation_mode: str
    summary: TestCodeGenerationSummary
    total_artifacts: int
    filtered_artifacts: int
    artifacts: list[GeneratedTestCode] = Field(default_factory=list)
