"""Pydantic v2 schemas for Execution Results Analysis & Intelligent Test Reporting Agent."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class FailureCategory(str, enum.Enum):
    """Deterministic classification categories for test and infrastructure failures."""

    ASSERTION_FAILURE = "ASSERTION_FAILURE"
    IMPORT_ERROR = "IMPORT_ERROR"
    FIXTURE_ERROR = "FIXTURE_ERROR"
    SETUP_ERROR = "SETUP_ERROR"
    TEARDOWN_ERROR = "TEARDOWN_ERROR"
    TIMEOUT = "TIMEOUT"
    ENVIRONMENT_ERROR = "ENVIRONMENT_ERROR"
    DEPENDENCY_ERROR = "DEPENDENCY_ERROR"
    SYNTAX_ERROR = "SYNTAX_ERROR"
    COLLECTION_ERROR = "COLLECTION_ERROR"
    UNKNOWN = "UNKNOWN"


class ConfidenceLevel(str, enum.Enum):
    """Evidence-grounded confidence tier."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class EvidenceKind(str, enum.Enum):
    """Explicit epistemic classification for every analysis conclusion."""

    CONFIRMED_EXECUTION_FACT = "confirmed_execution_fact"
    DIRECT_CODE_EVIDENCE = "direct_code_evidence"
    DEPENDENCY_ASSOCIATION = "dependency_association"
    INFERRED_HYPOTHESIS = "inferred_hypothesis"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class ExecutionAnalysisInput(BaseModel):
    """Validated task input for ExecutionResultsAgent."""

    analysis_id: int = Field(..., ge=1)
    execution_id: int = Field(..., ge=1)
    include_passed_tests: bool = True
    max_failures: int = Field(default=50, ge=1, le=200)


class FailureEvidence(BaseModel):
    """Grounded evidence item supporting a failure classification or correlation."""

    reference_id: str
    evidence_kind: EvidenceKind
    source_type: str
    file_path: Optional[str] = None
    symbol_name: Optional[str] = None
    excerpt: str = ""


class ChangeCorrelation(BaseModel):
    """Association between a test failure and changed components/dependency impact."""

    correlation_id: str
    failure_test_identifier: str
    changed_files: list[str] = Field(default_factory=list)
    changed_symbols: list[str] = Field(default_factory=list)
    dependency_paths: list[list[str]] = Field(default_factory=list)
    impact_finding_ids: list[int] = Field(default_factory=list)
    risk_levels: list[str] = Field(default_factory=list)
    association_type: str  # direct_reference | dependency_association | insufficient_evidence
    evidence_kind: EvidenceKind
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    confidence_level: ConfidenceLevel = ConfidenceLevel.INSUFFICIENT
    rationale: str
    evidence_references: list[str] = Field(default_factory=list)


class RootCauseHypothesis(BaseModel):
    """Non-confirmed, evidence-backed hypothesis for a failure or group of failures."""

    hypothesis_id: str
    description: str
    suspect_domain: str  # application_regression | test_defect | environment_issue | unknown
    related_failure_ids: list[str] = Field(default_factory=list)
    related_changed_files: list[str] = Field(default_factory=list)
    related_changed_symbols: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    missing_or_contradicting_evidence: list[str] = Field(default_factory=list)
    evidence_kind: EvidenceKind = EvidenceKind.INFERRED_HYPOTHESIS
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    confidence_level: ConfidenceLevel = ConfidenceLevel.INSUFFICIENT
    investigation_steps: list[str] = Field(default_factory=list)
    human_review_required: bool = True
    confirmed_root_cause: bool = False


class TestFailureAnalysis(BaseModel):
    """Structured analysis for a single test or infrastructure failure."""

    failure_id: str
    test_identifier: str
    code_artifact_id: Optional[str] = None
    is_infrastructure_failure: bool = False
    failure_message: str
    sanitized_traceback: Optional[str] = None
    failure_category: FailureCategory = FailureCategory.UNKNOWN
    classification_rationale: str
    related_files: list[str] = Field(default_factory=list)
    related_symbols: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    evidence_items: list[FailureEvidence] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    confidence_level: ConfidenceLevel = ConfidenceLevel.LOW
    root_cause_hypotheses: list[RootCauseHypothesis] = Field(default_factory=list)
    human_review_required: bool = True


class TestPassAnalysis(BaseModel):
    """Summary of a confirmed passed test."""

    test_identifier: str
    code_artifact_id: Optional[str] = None
    evidence_kind: EvidenceKind = EvidenceKind.CONFIRMED_EXECUTION_FACT


class TestSkipAnalysis(BaseModel):
    """Summary of a confirmed skipped test."""

    test_identifier: str
    code_artifact_id: Optional[str] = None
    reason: Optional[str] = None
    evidence_kind: EvidenceKind = EvidenceKind.CONFIRMED_EXECUTION_FACT


class ExecutionQualitySummary(BaseModel):
    """Confirmed execution metrics and parsing completeness indicators."""

    execution_id: int
    execution_status: str
    total_tests: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    duration_seconds: Optional[float] = None
    exit_code: Optional[int] = None
    timed_out: bool = False
    output_truncated: bool = False
    parsing_uncertain: bool = False
    uncertainty_notes: list[str] = Field(default_factory=list)


class ExecutionRecommendation(BaseModel):
    """Actionable next step derived from failure analysis and change correlation."""

    recommendation_id: str
    category: str  # debugging | regression_area | missing_test | environment_remediation | human_review
    priority: str  # HIGH | MEDIUM | LOW
    title: str
    description: str
    related_files: list[str] = Field(default_factory=list)
    related_failure_ids: list[str] = Field(default_factory=list)
    human_review_required: bool = True


class ExecutionAnalysisOutput(BaseModel):
    """Complete structured output produced by ExecutionResultsAgent."""

    executive_summary: str
    analysis_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    quality_summary: ExecutionQualitySummary
    passed_tests: list[TestPassAnalysis] = Field(default_factory=list)
    skipped_tests: list[TestSkipAnalysis] = Field(default_factory=list)
    failure_analyses: list[TestFailureAnalysis] = Field(default_factory=list)
    change_correlations: list[ChangeCorrelation] = Field(default_factory=list)
    root_cause_hypotheses: list[RootCauseHypothesis] = Field(default_factory=list)
    recommendations: list[ExecutionRecommendation] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    confidence_level: ConfidenceLevel = ConfidenceLevel.INSUFFICIENT
    human_review_required: bool = True
    limitations: list[str] = Field(default_factory=list)


class ExecutionReport(BaseModel):
    """Persisted execution analysis report API response."""

    report_id: int
    analysis_id: int
    execution_id: Optional[int] = None
    agent_execution_id: Optional[int] = None
    analysis_mode: str
    human_review_required: bool
    summary: str
    created_at: datetime
    output: ExecutionAnalysisOutput


class ExecutionReportListResponse(BaseModel):
    """Paginated list of persisted execution reports for an analysis."""

    analysis_id: int
    total: int
    items: list[ExecutionReport] = Field(default_factory=list)
