"""Pydantic v2 schemas for Evidence-Based Code Impact Analysis APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.db.models import ImpactLevel


class ImpactEvidenceResponse(BaseModel):
    """Traceable evidence record backing an impact finding."""

    id: Optional[int] = None
    source_type: str
    source_reference: str
    content: str
    confidence: float
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class ImpactPathResponse(BaseModel):
    """Dependency path connecting an origin change to an affected component."""

    origin_node_id: Optional[str] = None
    affected_node_id: Optional[str] = None
    path_nodes: list[str] = Field(default_factory=list)
    relationship_types: list[str] = Field(default_factory=list)
    source_file_paths: list[str] = Field(default_factory=list)
    depth: int = 1
    changed_symbol: dict[str, Any] = Field(default_factory=dict)


class ImpactFindingResponse(BaseModel):
    """Single scored and explained impact finding."""

    id: int
    analysis_id: int
    origin_node_id: Optional[str] = None
    affected_node_id: Optional[str] = None
    affected_component: str
    affected_file_path: Optional[str] = None
    affected_symbol: Optional[str] = None
    impact_score: float
    severity: ImpactLevel
    impact_type: str
    dependency_distance: int
    confidence: float
    explanation: str
    evidence_reference: Optional[str] = None
    impact_path: ImpactPathResponse = Field(default_factory=ImpactPathResponse)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class ImpactStatisticsResponse(BaseModel):
    """Aggregate statistics derived from persisted impact findings."""

    total_impacted_components: int = 0
    direct_impacts: int = 0
    indirect_impacts: int = 0
    findings_by_severity: dict[str, int] = Field(default_factory=dict)
    findings_by_file: dict[str, int] = Field(default_factory=dict)
    findings_by_symbol_type: dict[str, int] = Field(default_factory=dict)
    average_impact_score: float = 0.0
    highest_impact_score: float = 0.0
    maximum_dependency_depth: int = 0
    resolved_relationships: int = 0
    unresolved_relationships: int = 0
    findings_with_incomplete_evidence: int = 0


class ImpactWarningResponse(BaseModel):
    """Non-fatal warning emitted during impact analysis."""

    file_path: str
    message: str


class ImpactAnalysisResponse(BaseModel):
    """Complete or paginated impact analysis response."""

    analysis_id: int
    total_findings: int = 0
    statistics: ImpactStatisticsResponse = Field(default_factory=ImpactStatisticsResponse)
    findings: list[ImpactFindingResponse] = Field(default_factory=list)
    warnings: list[ImpactWarningResponse] = Field(default_factory=list)
