"""Pydantic v2 schemas for Code Dependency Graph APIs."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class GraphNodeResponse(BaseModel):
    """Serialized dependency graph node."""

    node_id: str
    node_type: str
    name: str
    qualified_name: str
    file_path: Optional[str] = None
    language: Optional[str] = None
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    depth: Optional[int] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdgeResponse(BaseModel):
    """Serialized directed dependency graph edge."""

    source_id: str
    target_id: str
    relationship_type: str
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    confidence: float = 1.0
    resolution_status: str = "resolved"
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphWarningResponse(BaseModel):
    """Non-fatal warning emitted during graph construction."""

    file_path: str
    message: str


class GraphStatisticsResponse(BaseModel):
    """Aggregate directed graph metrics."""

    total_nodes: int = 0
    total_edges: int = 0
    nodes_by_type: dict[str, int] = Field(default_factory=dict)
    edges_by_relationship: dict[str, int] = Field(default_factory=dict)
    files_analyzed: int = 0
    functions: int = 0
    classes: int = 0
    modules: int = 0
    external_dependencies: int = 0
    unresolved_relationships: int = 0
    circular_dependency_count: int = 0
    graph_density: float = 0.0
    connected_components: int = 0


class CircularDependencyNodeResponse(BaseModel):
    """Node participating in a circular import cycle."""

    node_id: str
    name: str
    file_path: Optional[str] = None


class CircularDependencyResponse(BaseModel):
    """Detected strongly connected import cycle."""

    cycle_length: int
    node_ids: list[str]
    nodes: list[CircularDependencyNodeResponse] = Field(default_factory=list)


class GraphResponse(BaseModel):
    """Complete or paginated dependency graph response."""

    analysis_id: int
    nodes: list[GraphNodeResponse] = Field(default_factory=list)
    edges: list[GraphEdgeResponse] = Field(default_factory=list)
    total_nodes: int = 0
    total_edges: int = 0
    statistics: GraphStatisticsResponse = Field(default_factory=GraphStatisticsResponse)
    cycles: list[CircularDependencyResponse] = Field(default_factory=list)
    warnings: list[GraphWarningResponse] = Field(default_factory=list)


class GraphTraversalResponse(BaseModel):
    """Result of a direct or transitive dependency/dependent traversal."""

    analysis_id: int
    node_id: str
    direction: str  # dependencies | dependents
    transitive: bool
    max_depth: int
    relationship_types: list[str] = Field(default_factory=list)
    total: int = 0
    nodes: list[GraphNodeResponse] = Field(default_factory=list)
