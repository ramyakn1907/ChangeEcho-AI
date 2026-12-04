"""Pydantic v2 schemas for the Dependency & Impact Reasoning Agent."""

from __future__ import annotations

import enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.change_understanding import AnalysisDepth


class DependencyConclusionCategory(str, enum.Enum):
    """Supported categories for evidence-grounded dependency conclusions."""

    DIRECT_DEPENDENCY = "DIRECT_DEPENDENCY"
    TRANSITIVE_DEPENDENCY = "TRANSITIVE_DEPENDENCY"
    SHARED_DEPENDENCY = "SHARED_DEPENDENCY"
    HIGH_BLAST_RADIUS = "HIGH_BLAST_RADIUS"
    UNRESOLVED_DEPENDENCY = "UNRESOLVED_DEPENDENCY"
    POTENTIAL_CASCADE_EFFECT = "POTENTIAL_CASCADE_EFFECT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class DependencyImpactInput(BaseModel):
    """Validated task input for DependencyImpactAgent."""

    analysis_id: int = Field(..., ge=1)
    file_filters: list[str] = Field(default_factory=list)
    symbol_filters: list[str] = Field(default_factory=list)
    traversal_depth: int = Field(default=3, ge=1, le=10)
    include_direct: bool = True
    include_transitive: bool = True
    include_evidence: bool = True
    include_unresolved: bool = True
    analysis_depth: AnalysisDepth = AnalysisDepth.STANDARD

    @field_validator("file_filters")
    @classmethod
    def validate_file_filters(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            norm = item.strip().replace("\\", "/")
            if not norm:
                continue
            if norm.startswith("/") or ".." in norm.split("/") or (len(norm) >= 2 and norm[1] == ":"):
                raise ValueError(f"Unsafe file filter path rejected: '{item}'.")
            cleaned.append(norm)
        return cleaned


class DependencyEvidenceReference(BaseModel):
    """Traceable reference to graph nodes, edges, impact findings, or evidence records."""

    reference_id: str
    source_type: str  # graph_node | graph_edge | impact_finding | evidence_record
    file_path: Optional[str] = None
    description: str = ""


class DependencyPath(BaseModel):
    """Directed dependency path connecting an origin changed node to an impacted node."""

    origin_node_id: str
    impacted_node_id: str
    path_nodes: list[str] = Field(default_factory=list)
    relationship_types: list[str] = Field(default_factory=list)
    path_length: int = Field(ge=1)
    is_direct: bool
    resolution_status: str = "resolved"
    evidence_references: list[str] = Field(default_factory=list)


class ImpactedComponent(BaseModel):
    """Prioritized downstream component affected by changed code."""

    node_id: str
    name: str
    qualified_name: str
    node_type: str
    file_path: Optional[str] = None
    impact_type: str  # direct | transitive | unresolved
    path_length: int = Field(ge=1)
    distinct_paths_count: int = Field(default=1, ge=1)
    relationship_types: list[str] = Field(default_factory=list)
    existing_impact_score: Optional[float] = None
    evidence_confidence: Optional[float] = None
    priority_score: float = Field(default=0.0, ge=0.0, le=100.0)
    resolution_status: str = "resolved"
    impact_finding_id: Optional[int] = None


class BlastRadiusSummary(BaseModel):
    """Deterministic, deduplicated blast-radius metrics."""

    changed_nodes_count: int = 0
    direct_dependents_count: int = 0
    transitive_dependents_count: int = 0
    impacted_files_count: int = 0
    impacted_symbols_count: int = 0
    unresolved_dependencies_count: int = 0
    affected_by_relationship_type: dict[str, int] = Field(default_factory=dict)
    highest_exposure_components: list[str] = Field(default_factory=list)
    calculation_method: str = (
        "Deduplicated counts over unique impacted node_ids reachable via incoming dependency edges "
        "(CALLS, INHERITS, IMPORTS, REFERENCES) up to traversal_depth."
    )


class ImpactReasoningConclusion(BaseModel):
    """Evidence-grounded conclusion produced by the Dependency & Impact Reasoning Agent."""

    conclusion_text: str
    category: DependencyConclusionCategory
    confidence_score: float = Field(ge=0.0, le=100.0)
    supporting_graph_nodes: list[str] = Field(default_factory=list)
    supporting_graph_edges: list[str] = Field(default_factory=list)
    impact_finding_ids: list[int] = Field(default_factory=list)
    evidence_record_ids: list[int] = Field(default_factory=list)
    dependency_path: list[str] = Field(default_factory=list)
    verification_status: str  # confirmed_graph_relationship | potential_cascade | unresolved | insufficient_evidence


class DependencyImpactOutput(BaseModel):
    """Complete structured output produced by DependencyImpactAgent."""

    executive_summary: str
    analysis_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    changed_components: list[str] = Field(default_factory=list)
    direct_dependents: list[ImpactedComponent] = Field(default_factory=list)
    transitive_dependents: list[ImpactedComponent] = Field(default_factory=list)
    dependency_paths: list[DependencyPath] = Field(default_factory=list)
    highest_exposure_components: list[ImpactedComponent] = Field(default_factory=list)
    blast_radius_summary: BlastRadiusSummary = Field(default_factory=BlastRadiusSummary)
    unresolved_dependencies: list[ImpactedComponent] = Field(default_factory=list)
    conclusions: list[ImpactReasoningConclusion] = Field(default_factory=list)
    evidence_references: list[DependencyEvidenceReference] = Field(default_factory=list)
    confidence_assessment: float = Field(default=0.0, ge=0.0, le=100.0)
    investigation_recommendations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class DependencyImpactRetrievalResponse(BaseModel):
    """Paginated API response for GET /api/v1/analyses/{analysis_id}/dependency-impact."""

    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    model_used: Optional[str] = None
    confidence_score: float
    total_direct_dependents: int
    total_transitive_dependents: int
    total_dependency_paths: int
    output: DependencyImpactOutput
