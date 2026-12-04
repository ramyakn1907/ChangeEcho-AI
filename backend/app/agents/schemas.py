"""Pydantic v2 schemas for the ChangeEcho AI multi-agent framework."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class AgentStatus(str, enum.Enum):
    """Execution status of a single agent run."""

    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


class AgentTaskInput(BaseModel):
    """Validated input passed to an agent's execute method."""

    task_type: str = Field(..., min_length=1, description="Task type identifier.")
    parameters: dict[str, Any] = Field(default_factory=dict)
    target_components: list[str] = Field(default_factory=list)


class AgentExecutionConfig(BaseModel):
    """Optional per-execution configuration for an agent."""

    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(default=None, ge=1)
    extra: dict[str, Any] = Field(default_factory=dict)


class ExecutionPolicy(BaseModel):
    """Orchestration policy governing sequencing, concurrency, failures, and timeouts."""

    sequential: bool = True
    stop_on_failure: bool = True
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    max_concurrency: int = Field(default=3, ge=1, le=20)


class AgentResult(BaseModel):
    """Structured output returned by every BaseAgent.execute implementation."""

    agent_name: str = Field(..., min_length=1)
    agent_version: str = Field(default="0.1.0")
    status: AgentStatus
    summary: str = Field(default="")
    structured_output: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    execution_duration_ms: float = Field(default=0.0, ge=0.0)
    model_used: Optional[str] = None
    token_usage: Optional[dict[str, Any]] = None

    @field_validator("confidence_score")
    @classmethod
    def validate_confidence_bounds(cls, value: float) -> float:
        if not (0.0 <= value <= 100.0):
            raise ValueError("confidence_score must be between 0 and 100.")
        return round(float(value), 2)


class AgentExecutionRequest(BaseModel):
    """Single agent invocation request inside an orchestrated execution."""

    agent_name: str = Field(..., min_length=1)
    task_input: AgentTaskInput
    config: Optional[AgentExecutionConfig] = None
    depends_on: list[str] = Field(default_factory=list)


class ExecuteAgentsRequest(BaseModel):
    """API request payload for POST /api/v1/analyses/{analysis_id}/agents/execute."""

    requests: list[AgentExecutionRequest] = Field(..., min_length=1)
    policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)


class AgentInfoResponse(BaseModel):
    """Metadata describing a registered agent."""

    agent_name: str
    agent_description: str
    agent_version: str
    supported_task_types: list[str]


class AgentExecutionRecordResponse(BaseModel):
    """Persisted AgentExecution row serialized for API responses."""

    id: int
    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    input_metadata: dict[str, Any] = Field(default_factory=dict)
    structured_output: dict[str, Any] = Field(default_factory=dict)
    confidence_score: float
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    model_used: Optional[str] = None
    token_usage: Optional[dict[str, Any]] = None
    execution_duration: float
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class OrchestratedExecutionSummary(BaseModel):
    """Consolidated summary returned by AgentOrchestrator.run and execution API."""

    analysis_id: int
    overall_status: AgentStatus
    total_requested: int
    succeeded: int
    partial: int
    failed: int
    skipped: int
    results: list[AgentResult] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
