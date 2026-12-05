"""Pydantic v2 schemas for Change Detection and Diff Analysis APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import AnalysisStatus, FileChangeType


class AnalyzeChangesRequest(BaseModel):
    """Request payload for triggering repository change analysis."""

    base_commit: Optional[str] = Field(
        default=None,
        description="Base commit SHA or ref for GitHub repositories (defaults to target~1).",
    )
    target_commit: str = Field(
        default="HEAD",
        description="Target commit SHA or ref for GitHub repositories.",
    )
    baseline_repository_id: Optional[int] = Field(
        default=None,
        description="Baseline ZIP repository ID to compare against when analyzing a ZIP repository.",
    )
    include_unchanged: bool = Field(
        default=False,
        description="Whether to include unchanged files in the response.",
    )


class LineRangeResponse(BaseModel):
    """Contiguous 1-based line range."""

    start: int
    end: int


class ChangedLineResponse(BaseModel):
    """Extracted line-level change details for a file."""

    added_lines: list[int] = Field(default_factory=list)
    deleted_lines: list[int] = Field(default_factory=list)
    modified_line_ranges: list[LineRangeResponse] = Field(default_factory=list)
    context_ranges: list[LineRangeResponse] = Field(default_factory=list)
    total_additions: int = 0
    total_deletions: int = 0


class ChangedSymbolResponse(BaseModel):
    """AST-detected symbol-level change within a file."""

    model_config = ConfigDict(from_attributes=True)

    id: Optional[int] = None
    symbol_name: str
    qualified_name: str
    symbol_type: str
    symbol_change_type: str
    old_start_line: Optional[int] = None
    old_end_line: Optional[int] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    signature_changed: bool = False
    old_signature: Optional[str] = None
    new_signature: Optional[str] = None


class DiffWarningResponse(BaseModel):
    """Non-fatal warning recorded during diff or AST analysis."""

    file_path: str
    message: str


class FileChangeResponse(BaseModel):
    """Structured file change, diff, and symbol changes."""

    file_path: str
    previous_file_path: Optional[str] = None
    change_type: FileChangeType
    language: Optional[str] = None
    added_lines: int = 0
    deleted_lines: int = 0
    unified_diff: str = ""
    changed_lines: ChangedLineResponse = Field(default_factory=ChangedLineResponse)
    symbols: list[ChangedSymbolResponse] = Field(default_factory=list)
    warnings: list[DiffWarningResponse] = Field(default_factory=list)


class DiffStatisticsResponse(BaseModel):
    """Aggregate change statistics for an analysis."""

    total_files: int = 0
    added_files: int = 0
    modified_files: int = 0
    deleted_files: int = 0
    renamed_files: int = 0
    unchanged_files: int = 0
    total_additions: int = 0
    total_deletions: int = 0
    total_symbol_changes: int = 0
    languages: list[str] = Field(default_factory=list)


class DiffAnalysisResponse(BaseModel):
    """Complete change analysis response."""

    analysis_id: int
    repository_id: int
    status: AnalysisStatus
    base_commit: Optional[str] = None
    target_commit: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    statistics: DiffStatisticsResponse
    files: list[FileChangeResponse] = Field(default_factory=list)
    warnings: list[DiffWarningResponse] = Field(default_factory=list)


class AnalysisSummaryResponse(BaseModel):
    """Lightweight summary of a persisted Analysis record (used for history and navigation)."""

    analysis_id: int
    repository_id: int
    repository_name: Optional[str] = None
    status: AnalysisStatus
    base_commit: Optional[str] = None
    target_commit: Optional[str] = None
    current_stage: Optional[str] = None
    progress_percentage: float = 0.0
    changed_file_count: int = 0
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class AnalysisListResponse(BaseModel):
    """Paginated list of analyses, newest first."""

    total: int
    skip: int
    limit: int
    items: list[AnalysisSummaryResponse] = Field(default_factory=list)
