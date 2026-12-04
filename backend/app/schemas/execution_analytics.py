"""Pydantic v2 schemas for Advanced Execution Analytics & Historical Regression Intelligence."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class AnalyticsPeriod(str, enum.Enum):
    """Supported historical analytics time windows."""

    LAST_7_DAYS = "LAST_7_DAYS"
    LAST_30_DAYS = "LAST_30_DAYS"
    LAST_90_DAYS = "LAST_90_DAYS"
    ALL_TIME = "ALL_TIME"
    CUSTOM = "CUSTOM"


class FailureTrend(str, enum.Enum):
    """Observed failure rate trajectory."""

    INCREASING = "INCREASING"
    DECREASING = "DECREASING"
    STABLE = "STABLE"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class ReliabilityCategory(str, enum.Enum):
    """Test reliability classification."""

    RELIABLE = "RELIABLE"
    MOSTLY_RELIABLE = "MOSTLY_RELIABLE"
    UNSTABLE = "UNSTABLE"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class FlakinessClassification(str, enum.Enum):
    """Potential flakiness classification."""

    POTENTIAL_FLAKY = "POTENTIAL_FLAKY"
    NOT_ENOUGH_EVIDENCE = "NOT_ENOUGH_EVIDENCE"
    NO_FLAKINESS_DETECTED = "NO_FLAKINESS_DETECTED"


class ExecutionAnalyticsRequest(BaseModel):
    """Validated request parameters for historical execution analytics."""

    period: AnalyticsPeriod = AnalyticsPeriod.ALL_TIME
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    min_flaky_observations: int = Field(default=5, ge=2, le=100)
    min_reliability_observations: int = Field(default=3, ge=1, le=100)
    test_identifier: Optional[str] = None
    framework: Optional[str] = None
    execution_status: Optional[str] = None
    execution_mode: Optional[str] = None


class HistoricalExecutionRecord(BaseModel):
    """Normalized historical execution record derived from TestExecution & TestResult."""

    execution_id: int
    analysis_id: int
    repository_id: int
    parent_execution_id: Optional[int] = None
    retry_attempt: int = 0
    execution_status: str
    framework: str = "pytest"
    execution_mode: Optional[str] = None
    timed_out: bool = False
    error_details: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    test_results: list[dict] = Field(default_factory=list)


class ExecutionAnalyticsSummary(BaseModel):
    """Aggregate execution summary with explicit sample sizes and data availability."""

    period: AnalyticsPeriod
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None
    sample_size: int = 0
    unique_tests_count: int = 0
    total_executions: int = 0
    passed_executions: int = 0
    failed_executions: int = 0
    skipped_executions: int = 0
    cancelled_executions: int = 0
    pass_rate_denominator: int = 0
    pass_rate: Optional[float] = None
    failure_rate: Optional[float] = None
    pass_rate_note: str = (
        "Pass/failure rates exclude cancelled, skipped, and incomplete executions from the denominator."
    )
    average_duration_seconds: Optional[float] = None
    median_duration_seconds: Optional[float] = None
    duration_sample_size: int = 0
    data_available: bool = False


class TestReliabilityMetrics(BaseModel):
    """Deterministic reliability scoring for a unique test identity."""

    test_identifier: str
    total_observations: int = 0
    passed_count: int = 0
    failed_count: int = 0
    skipped_count: int = 0
    retry_count: int = 0
    pass_rate: Optional[float] = None
    reliability_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    reliability_category: ReliabilityCategory = ReliabilityCategory.INSUFFICIENT_DATA
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None
    rationale: str = ""


class FailureFrequencyMetric(BaseModel):
    """Failure frequency breakdown by category and test."""

    sample_size: int = 0
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None
    failures_by_category: dict[str, int] = Field(default_factory=dict)
    failures_by_test: dict[str, int] = Field(default_factory=dict)


class FailureTrendMetric(BaseModel):
    """Time-ordered failure rate trend."""

    trend: FailureTrend = FailureTrend.INSUFFICIENT_DATA
    sample_size: int = 0
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None
    earlier_failure_rate: Optional[float] = None
    recent_failure_rate: Optional[float] = None
    bucket_points: list[dict] = Field(default_factory=list)
    rationale: str = ""


class FlakyTestCandidate(BaseModel):
    """Potential flaky-test assessment requiring human review."""

    test_identifier: str
    total_completed_observations: int = 0
    passed_count: int = 0
    failed_count: int = 0
    outcome_transition_count: int = 0
    flakiness_indicator: float = Field(default=0.0, ge=0.0, le=1.0)
    classification: FlakinessClassification = FlakinessClassification.NOT_ENOUGH_EVIDENCE
    failure_pattern_type: str = "insufficient_evidence"
    supporting_execution_ids: list[int] = Field(default_factory=list)
    failure_categories: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    human_review_required: bool = True
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None


class RegressionPattern(BaseModel):
    """Correlated historical failure pattern across analyses/components (not proof of causation)."""

    pattern_id: str
    pattern_type: str
    description: str
    affected_tests: list[str] = Field(default_factory=list)
    related_source_components: list[str] = Field(default_factory=list)
    historical_execution_ids: list[int] = Field(default_factory=list)
    related_analysis_ids: list[int] = Field(default_factory=list)
    failure_categories: list[str] = Field(default_factory=list)
    evidence_strength: str = "unknown"
    confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    human_review_required: bool = True
    sample_size: int = 0
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None


class ExecutionDurationMetric(BaseModel):
    """Observed execution duration statistics (excluding missing durations)."""

    sample_size: int = 0
    time_range_start: Optional[datetime] = None
    time_range_end: Optional[datetime] = None
    mean_duration_seconds: Optional[float] = None
    median_duration_seconds: Optional[float] = None
    min_duration_seconds: Optional[float] = None
    max_duration_seconds: Optional[float] = None
    duration_stddev_seconds: Optional[float] = None
    duration_trend: FailureTrend = FailureTrend.INSUFFICIENT_DATA
    slowest_tests: list[dict] = Field(default_factory=list)
    duration_spike_tests: list[dict] = Field(default_factory=list)


class HistoricalComparison(BaseModel):
    """Comparison between two historical runs, orchestrations, or periods."""

    baseline_label: str
    current_label: str
    baseline_sample_size: int = 0
    current_sample_size: int = 0
    baseline_pass_rate: Optional[float] = None
    current_pass_rate: Optional[float] = None
    pass_rate_delta: Optional[float] = None
    baseline_failure_rate: Optional[float] = None
    current_failure_rate: Optional[float] = None
    failure_rate_delta: Optional[float] = None
    newly_failing_tests: list[str] = Field(default_factory=list)
    recovered_tests: list[str] = Field(default_factory=list)
    recurring_failures: list[str] = Field(default_factory=list)
    new_failure_categories: list[str] = Field(default_factory=list)
    baseline_mean_duration_seconds: Optional[float] = None
    current_mean_duration_seconds: Optional[float] = None
    duration_delta_seconds: Optional[float] = None
    newly_detected_flaky_tests: list[str] = Field(default_factory=list)
    population_difference_note: Optional[str] = None


class ExecutionAnalyticsRecommendation(BaseModel):
    """Actionable evidence-backed analytics recommendation."""

    recommendation_id: str
    category: str
    priority: str
    title: str
    description: str
    evidence_references: list[str] = Field(default_factory=list)
    human_review_required: bool = True


class ExecutionAnalyticsResponse(BaseModel):
    """Complete structured output produced by ExecutionAnalyticsAgent."""

    executive_summary: str
    analytics_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    repository_id: Optional[int] = None
    analysis_id: Optional[int] = None
    summary: ExecutionAnalyticsSummary
    reliability_metrics: list[TestReliabilityMetrics] = Field(default_factory=list)
    reliability_distribution: dict[str, int] = Field(default_factory=dict)
    failure_frequency: FailureFrequencyMetric
    failure_trend: FailureTrendMetric
    flaky_test_candidates: list[FlakyTestCandidate] = Field(default_factory=list)
    regression_patterns: list[RegressionPattern] = Field(default_factory=list)
    duration_metrics: ExecutionDurationMetric
    historical_comparison: Optional[HistoricalComparison] = None
    recommendations: list[ExecutionAnalyticsRecommendation] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    human_review_required: bool = True
    limitations: list[str] = Field(default_factory=list)


class AnalyticsReportPersistedResponse(BaseModel):
    """Persisted ExecutionAnalytics API wrapper."""

    report_id: int
    repository_id: Optional[int] = None
    analysis_id: Optional[int] = None
    analytics_mode: str
    human_review_required: bool
    created_at: datetime
    analytics: ExecutionAnalyticsResponse
