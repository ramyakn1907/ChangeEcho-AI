"""Pydantic v2 schemas for Test Execution Orchestration & Parallel Execution Management."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ExecutionMode(str, enum.Enum):
    """Supported execution orchestration scheduling modes."""

    SEQUENTIAL = "SEQUENTIAL"
    PARALLEL = "PARALLEL"
    BATCHED = "BATCHED"


class OrchestrationStatus(str, enum.Enum):
    """Lifecycle states for an ExecutionOrchestration run."""

    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    CANCELLING = "CANCELLING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class BatchStatus(str, enum.Enum):
    """Lifecycle states for an ExecutionBatchRecord."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    SKIPPED = "SKIPPED"


class RetryPolicy(str, enum.Enum):
    """Supported retry policies for failed executions."""

    NONE = "NONE"
    RETRY_FAILED = "RETRY_FAILED"
    RETRY_TRANSIENT_ONLY = "RETRY_TRANSIENT_ONLY"


class ExecutionConcurrencyConfig(BaseModel):
    """Bounded concurrency, batching, and timeout limits."""

    max_concurrency: int = Field(default=2, ge=1, le=8)
    batch_size: int = Field(default=5, ge=1, le=50)
    concurrent_within_batch: bool = False
    per_test_timeout_seconds: int = Field(default=60, ge=5, le=300)
    max_total_execution_seconds: int = Field(default=600, ge=10, le=3600)


class ExecutionRetryPolicy(BaseModel):
    """Bounded retry configuration."""

    policy: RetryPolicy = RetryPolicy.NONE
    max_retries: int = Field(default=0, ge=0, le=3)


class TestApprovalGrant(BaseModel):
    """Explicit human approval grant for a single test artifact in a regression plan."""

    test_identifier: str = Field(..., min_length=1, max_length=255)
    code_identifier: str = Field(..., min_length=1, max_length=64)
    explicit_approval: bool = False
    approved_by: Optional[str] = Field(default=None, max_length=128)
    review_acknowledged: bool = False
    expected_code_sha256: Optional[str] = Field(default=None, max_length=64)


class ExecutionOrchestrationRequest(BaseModel):
    """Validated request to orchestrate execution of an approved RegressionPlan."""

    execution_mode: ExecutionMode = ExecutionMode.SEQUENTIAL
    concurrency: ExecutionConcurrencyConfig = Field(default_factory=ExecutionConcurrencyConfig)
    retry_policy: ExecutionRetryPolicy = Field(default_factory=ExecutionRetryPolicy)
    stop_on_first_failure: bool = False
    test_approvals: list[TestApprovalGrant] = Field(default_factory=list)


class OrchestratedTest(BaseModel):
    """Approval & validation outcome for a single test in the regression plan."""

    test_identifier: str
    code_identifier: Optional[str] = None
    execution_id: Optional[int] = None
    approved: bool = False
    blocked: bool = False
    block_reason: Optional[str] = None
    priority_score: float = 0.0
    retry_attempt: int = 0


class ExecutionBatchResult(BaseModel):
    """Summary counts for a single execution batch."""

    success_count: int = 0
    failure_count: int = 0
    skipped_count: int = 0
    cancelled_count: int = 0
    error_summary: Optional[str] = None


class ExecutionBatch(BaseModel):
    """API representation of an ExecutionBatchRecord."""

    batch_id: int
    orchestration_id: int
    sequence_number: int
    execution_ids: list[int] = Field(default_factory=list)
    status: BatchStatus
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    success_count: int = 0
    failure_count: int = 0
    skipped_count: int = 0
    error_summary: Optional[str] = None


class ExecutionProgress(BaseModel):
    """Real-time progress computed strictly from persisted TestExecution records."""

    orchestration_id: int
    status: OrchestrationStatus
    total_tests: int = 0
    approved_tests: int = 0
    blocked_tests: int = 0
    pending_tests: int = 0
    running_tests: int = 0
    completed_tests: int = 0
    passed_tests: int = 0
    failed_tests: int = 0
    skipped_tests: int = 0
    cancelled_tests: int = 0
    current_batch: Optional[int] = None
    progress_percentage: float = 0.0
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    elapsed_duration_seconds: Optional[float] = None


class ExecutionOrchestrationSummary(BaseModel):
    """Frontend-ready summary including sandbox readiness and retry/failure details."""

    orchestration_id: int
    execution_mode: ExecutionMode
    status: OrchestrationStatus
    progress: ExecutionProgress
    retry_policy: RetryPolicy
    retries_triggered: int = 0
    sandbox_ready: bool = False
    sandbox_detail: str = ""
    failure_summaries: list[str] = Field(default_factory=list)


class ExecutionOrchestrationResponse(BaseModel):
    """Complete API representation of an ExecutionOrchestration."""

    orchestration_id: int
    analysis_id: int
    regression_plan_id: int
    execution_mode: ExecutionMode
    status: OrchestrationStatus
    concurrency: ExecutionConcurrencyConfig
    retry_policy: ExecutionRetryPolicy
    stop_on_first_failure: bool
    progress: ExecutionProgress
    orchestrated_tests: list[OrchestratedTest] = Field(default_factory=list)
    blocked_tests: list[OrchestratedTest] = Field(default_factory=list)
    batches: list[ExecutionBatch] = Field(default_factory=list)
    sandbox_ready: bool = False
    sandbox_detail: str = ""
    error_summary: Optional[str] = None
    created_at: datetime


class ExecutionCancellationResponse(BaseModel):
    """Response returned when cancelling an orchestration."""

    orchestration_id: int
    status: OrchestrationStatus
    cancelled_executions: int = 0
    preserved_completed_executions: int = 0
    message: str


class ExecutionOrchestrationListResponse(BaseModel):
    """Paginated list of orchestrations for an analysis."""

    analysis_id: int
    total: int
    items: list[ExecutionOrchestrationResponse] = Field(default_factory=list)
