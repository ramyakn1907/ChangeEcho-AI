"""Pydantic v2 schemas for Analysis Orchestration Engine APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.db.models import AnalysisStatus
from app.schemas.diff import DiffStatisticsResponse, FileChangeResponse
from app.schemas.graph import GraphStatisticsResponse
from app.schemas.impact import ImpactFindingResponse
from app.schemas.risk import RiskStatisticsResponse


class RunAnalysisRequest(BaseModel):
    """Request payload for starting the complete analysis pipeline."""

    base_commit: Optional[str] = Field(
        default=None,
        description="Base commit SHA or ref for GitHub repositories.",
    )
    target_commit: str = Field(
        default="HEAD",
        description="Target commit SHA or ref for GitHub repositories.",
    )
    baseline_repository_id: Optional[int] = Field(
        default=None,
        description="Baseline ZIP repository ID for ZIP snapshot comparisons.",
    )
    max_depth: int = Field(
        default=4,
        ge=1,
        le=15,
        description="Maximum dependency traversal depth for impact analysis.",
    )
    include_unchanged: bool = Field(
        default=False,
        description="Whether to include unchanged files in diff persistence.",
    )


class StageExecutionResponse(BaseModel):
    """Execution state of a single pipeline stage."""

    stage_name: str
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    error: Optional[str] = None


class PipelineStartResponse(BaseModel):
    """Response returned when starting or retrying an analysis pipeline."""

    analysis_id: int
    repository_id: int
    status: AnalysisStatus
    current_stage: Optional[str] = None
    progress_percentage: float = 0.0
    retry_count: int = 0
    stages: list[StageExecutionResponse] = Field(default_factory=list)


class PipelineStatusResponse(BaseModel):
    """Detailed pipeline progress and stage tracking response."""

    analysis_id: int
    repository_id: int
    status: AnalysisStatus
    current_stage: Optional[str] = None
    progress_percentage: float = 0.0
    retry_count: int = 0
    completed_stages: list[str] = Field(default_factory=list)
    pending_stages: list[str] = Field(default_factory=list)
    failed_stages: list[str] = Field(default_factory=list)
    skipped_stages: list[str] = Field(default_factory=list)
    stages: list[StageExecutionResponse] = Field(default_factory=list)
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class RetryAnalysisResponse(BaseModel):
    """Response returned when retrying a failed or partially completed analysis."""

    analysis_id: int
    status: AnalysisStatus
    retry_count: int
    resumed_from_stage: Optional[str] = None
    preserved_stages: list[str] = Field(default_factory=list)
    stages: list[StageExecutionResponse] = Field(default_factory=list)


class AnalysisReportResponse(BaseModel):
    """Persisted consolidated analysis report."""

    id: int
    analysis_id: int
    summary: str
    risk_score: float
    report_json: dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class CompleteAnalysisResponse(BaseModel):
    """Consolidated response aggregating all completed pipeline stage outputs."""

    analysis_id: int
    repository_id: int
    status: AnalysisStatus
    progress_percentage: float
    change_statistics: DiffStatisticsResponse = Field(default_factory=DiffStatisticsResponse)
    changed_files: list[FileChangeResponse] = Field(default_factory=list)
    total_changed_files: int = 0
    graph_statistics: GraphStatisticsResponse = Field(default_factory=GraphStatisticsResponse)
    impact_findings: list[ImpactFindingResponse] = Field(default_factory=list)
    total_impact_findings: int = 0
    evidence_quality_summary: dict[str, Any] = Field(default_factory=dict)
    risk_statistics: RiskStatisticsResponse = Field(default_factory=RiskStatisticsResponse)
    report: Optional[AnalysisReportResponse] = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
