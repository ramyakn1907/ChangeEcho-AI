"""Pydantic v2 schemas for the Test Execution Engine foundation."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.test_code_generation import TestFramework, TestLanguage

_FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "command",
        "shell",
        "shell_command",
        "exec",
        "eval",
        "filesystem_path",
        "env",
        "environment",
        "secret",
        "token",
        "password",
    }
)


class TestExecutionStatus(str, enum.Enum):
    """Lifecycle states for a controlled test execution request."""

    __test__ = False

    PENDING = "pending"
    APPROVED = "approved"
    QUEUED = "queued"
    PREPARING = "preparing"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    TIMED_OUT = "timed_out"


class TestExecutionConfiguration(BaseModel):
    """Validated execution limits and runtime target."""

    __test__ = False

    language: TestLanguage = TestLanguage.PYTHON
    framework: TestFramework = TestFramework.PYTEST
    timeout_seconds: int = Field(default=60, ge=5, le=600)
    max_test_count: int = Field(default=50, ge=1, le=200)


class TestExecutionRequest(BaseModel):
    """Validated request to prepare and queue generated test code for execution."""

    __test__ = False

    generated_code_ids: list[str] = Field(..., min_length=1, max_length=200)
    explicit_approval: bool = False
    approved_by: Optional[str] = Field(default=None, max_length=128)
    approval_notes: Optional[str] = Field(default=None, max_length=1000)
    review_acknowledged: bool = False
    language: TestLanguage = TestLanguage.PYTHON
    framework: TestFramework = TestFramework.PYTEST
    timeout_seconds: int = Field(default=60, ge=5, le=600)
    max_test_count: int = Field(default=50, ge=1, le=200)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("generated_code_ids")
    @classmethod
    def _validate_code_ids(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            item = raw.strip()
            if not item or "/" in item or "\\" in item or ".." in item:
                raise ValueError(f"Invalid generated_code_id '{raw}'.")
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
        if not cleaned:
            raise ValueError("At least one valid generated_code_id is required.")
        return cleaned

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        for key in value:
            if str(key).strip().lower() in _FORBIDDEN_METADATA_KEYS:
                raise ValueError(
                    f"Forbidden metadata key '{key}': arbitrary commands, paths, and secrets are not permitted."
                )
        return value


class TestExecutionSummary(BaseModel):
    """Summary statistics and sandbox capability status for an execution request."""

    __test__ = False

    total_selected: int = 0
    total_tests: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    execution_enabled: bool = False
    sandbox_mode: str = "preparation_only"
    note: str = (
        "Execution preparation only: actual test code execution is disabled until a Docker sandbox runner is enabled."
    )


class TestExecutionLog(BaseModel):
    """Structured execution lifecycle log entry."""

    __test__ = False

    timestamp: datetime
    level: str = "INFO"
    stage: str
    message: str


class TestExecutionResult(BaseModel):
    """Single persisted test result item associated with an execution."""

    __test__ = False

    id: int
    test_name: str
    status: str
    output: Optional[str] = None
    error_message: Optional[str] = None
    sanitized_traceback: Optional[str] = None
    code_identifier: Optional[str] = None
    duration: Optional[float] = None


class TestExecutionResponse(BaseModel):
    """API representation of a TestExecution lifecycle record."""

    __test__ = False

    execution_id: int
    analysis_id: int
    selected_code_ids: list[str] = Field(default_factory=list)
    configuration: TestExecutionConfiguration
    explicit_approval: bool
    approved_by: Optional[str] = None
    approval_notes: Optional[str] = None
    execution_status: TestExecutionStatus
    created_at: datetime
    approved_at: Optional[datetime] = None
    queued_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    summary: TestExecutionSummary = Field(default_factory=TestExecutionSummary)
    error_details: Optional[str] = None
    container_id: Optional[str] = None
    exit_code: Optional[int] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    output_truncated: bool = False
    timed_out: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    execution_enabled: bool = False


class TestExecutionListResponse(BaseModel):
    """Paginated list of test execution records for an analysis."""

    __test__ = False

    analysis_id: int
    total: int
    items: list[TestExecutionResponse] = Field(default_factory=list)


class TestExecutionResultsResponse(BaseModel):
    """Persisted results and lifecycle logs for a single test execution."""

    __test__ = False

    execution_id: int
    analysis_id: int
    execution_status: TestExecutionStatus
    summary: TestExecutionSummary
    results: list[TestExecutionResult] = Field(default_factory=list)
    logs: list[TestExecutionLog] = Field(default_factory=list)
    error_details: Optional[str] = None
    exit_code: Optional[int] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    output_truncated: bool = False
    timed_out: bool = False
