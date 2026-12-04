"""Code Dependency Graph API endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import networkx as nx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Analysis, GraphEdge, GraphNode, Repository, RepositorySourceType
from app.db.session import get_db
from app.schemas.graph import (
    CircularDependencyResponse,
    GraphEdgeResponse,
    GraphNodeResponse,
    GraphResponse,
    GraphStatisticsResponse,
    GraphTraversalResponse,
    GraphWarningResponse,
)
from app.services.github_service import (
    GitHubIngestionError,
    cleanup_repository_workspace,
    clone_repository,
    get_repository_files,
)
from app.services.graph_service import (
    build_repository_graph,
    calculate_graph_statistics,
    detect_circular_dependencies,
    get_direct_dependencies,
    get_direct_dependents,
    get_node_details,
    get_transitive_dependencies,
    get_transitive_dependents,
    serialize_graph,
)

router = APIRouter()


def _get_analysis_or_404(db: Session, analysis_id: int) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return analysis


def _load_snapshot_for_analysis(db: Session, analysis: Analysis) -> tuple[dict[str, str], str]:
    """Resolve source file snapshot for an Analysis from ZIP metadata, GitHub, or changed_files."""
    repository: Repository | None = db.get(Repository, analysis.repository_id)
    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Associated repository was not found.",
        )

    repo_meta = repository.ingestion_metadata or {}
    if isinstance(repo_meta.get("snapshot_files"), dict):
        return dict(repo_meta["snapshot_files"]), repository.name

    if repository.source_type == RepositorySourceType.GITHUB and repository.repository_url:
        settings = get_settings()
        cloned_path: Path | None = None
        try:
            branch_or_ref = repository.default_branch
            cloned_path = clone_repository(
                repository_url=repository.repository_url,
                branch=branch_or_ref,
            )
            discovered = get_repository_files(cloned_path)
            snapshot: dict[str, str] = {}
            for item in discovered:
                rel = item["relative_path"]
                candidate = (cloned_path / rel).resolve()
                if candidate.is_file() and item["size_bytes"] <= settings.MAX_FILE_SIZE_BYTES:
                    try:
                        snapshot[rel] = candidate.read_text(encoding="utf-8")
                    except (UnicodeDecodeError, OSError):
                        pass
            return snapshot, repository.name
        except GitHubIngestionError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to retrieve repository snapshot for graph construction.",
            ) from exc
        finally:
            if cloned_path is not None:
                cleanup_repository_workspace(cloned_path.parent)

    reconstructed: dict[str, str] = {}
    for cf in analysis.changed_files:
        if cf.new_content is not None:
            reconstructed[cf.file_path] = cf.new_content
    if reconstructed:
        return reconstructed, repository.name

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="No repository snapshot is available to build the dependency graph.",
    )


def _persist_graph(
    db: Session,
    analysis: Analysis,
    serialized: dict[str, Any],
) -> None:
    """Replace existing GraphNode/GraphEdge rows for analysis_id and persist new ones."""
    db.execute(delete(GraphEdge).where(GraphEdge.analysis_id == analysis.id))
    db.execute(delete(GraphNode).where(GraphNode.analysis_id == analysis.id))
    db.flush()

    identifier_to_db_id: dict[str, int] = {}
    for node in serialized["nodes"]:
        db_node = GraphNode(
            analysis_id=analysis.id,
            node_type=node["node_type"],
            node_identifier=node["node_id"],
            metadata_json={
                "name": node.get("name"),
                "qualified_name": node.get("qualified_name"),
                "file_path": node.get("file_path"),
                "language": node.get("language"),
                "start_line": node.get("start_line"),
                "end_line": node.get("end_line"),
                **(node.get("metadata") or {}),
            },
        )
        db.add(db_node)
        db.flush()
        identifier_to_db_id[node["node_id"]] = db_node.id

    for edge in serialized["edges"]:
        src_db_id = identifier_to_db_id.get(edge["source_id"])
        dst_db_id = identifier_to_db_id.get(edge["target_id"])
        if src_db_id is None or dst_db_id is None:
            continue
        db.add(
            GraphEdge(
                analysis_id=analysis.id,
                source_node_id=src_db_id,
                target_node_id=dst_db_id,
                relationship_type=edge["relationship_type"],
                metadata_json={
                    "file_path": edge.get("file_path"),
                    "line_number": edge.get("line_number"),
                    "confidence": edge.get("confidence", 1.0),
                    "resolution_status": edge.get("resolution_status", "resolved"),
                    **(edge.get("metadata") or {}),
                },
            )
        )

    meta = dict(analysis.diff_metadata or {})
    meta["graph_warnings"] = serialized.get("warnings", [])
    analysis.diff_metadata = meta
    db.commit()


def _load_nx_graph_from_db(db: Session, analysis: Analysis) -> tuple[nx.MultiDiGraph, list[dict[str, str]]]:
    """Reconstruct a NetworkX MultiDiGraph from persisted GraphNode and GraphEdge rows."""
    db_nodes = list(
        db.execute(select(GraphNode).where(GraphNode.analysis_id == analysis.id)).scalars().all()
    )
    if not db_nodes:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dependency graph has not been built for this analysis yet.",
        )

    graph = nx.MultiDiGraph()
    db_id_to_identifier: dict[int, str] = {}

    for node in db_nodes:
        meta = dict(node.metadata_json or {})
        name = meta.pop("name", node.node_identifier)
        qualified_name = meta.pop("qualified_name", node.node_identifier)
        file_path = meta.pop("file_path", None)
        language = meta.pop("language", None)
        start_line = meta.pop("start_line", None)
        end_line = meta.pop("end_line", None)

        graph.add_node(
            node.node_identifier,
            node_id=node.node_identifier,
            node_type=node.node_type,
            name=name,
            qualified_name=qualified_name,
            file_path=file_path,
            language=language,
            start_line=start_line,
            end_line=end_line,
            metadata=meta,
        )
        db_id_to_identifier[node.id] = node.node_identifier

    db_edges = list(
        db.execute(select(GraphEdge).where(GraphEdge.analysis_id == analysis.id)).scalars().all()
    )
    for edge in db_edges:
        src_ident = db_id_to_identifier.get(edge.source_node_id)
        dst_ident = db_id_to_identifier.get(edge.target_node_id)
        if src_ident is None or dst_ident is None:
            continue
        emeta = dict(edge.metadata_json or {})
        file_path = emeta.pop("file_path", None)
        line_number = emeta.pop("line_number", None)
        confidence = emeta.pop("confidence", 1.0)
        resolution_status = emeta.pop("resolution_status", "resolved")
        graph.add_edge(
            src_ident,
            dst_ident,
            relationship_type=edge.relationship_type,
            file_path=file_path,
            line_number=line_number,
            confidence=confidence,
            resolution_status=resolution_status,
            metadata=emeta,
        )

    warnings = list((analysis.diff_metadata or {}).get("graph_warnings", []))
    return graph, warnings


def _resolve_node_id(graph: nx.MultiDiGraph, raw_node_id: str) -> str:
    if raw_node_id in graph:
        return raw_node_id
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Graph node '{raw_node_id}' was not found.",
    )


@router.post(
    "/analyses/{analysis_id}/build-graph",
    response_model=GraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Build dependency graph for an analysis",
    description="Parse repository snapshot, construct a NetworkX dependency graph, and persist nodes and edges.",
)
def build_graph_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> GraphResponse:
    """Build and persist the code dependency graph for analysis_id."""
    analysis = _get_analysis_or_404(db, analysis_id)
    snapshot, repo_name = _load_snapshot_for_analysis(db, analysis)
    built = build_repository_graph(snapshot, repository_name=repo_name)
    serialized = serialize_graph(built.graph, warnings=built.warnings)
    _persist_graph(db, analysis, serialized)

    return GraphResponse(
        analysis_id=analysis.id,
        nodes=[GraphNodeResponse(**n) for n in serialized["nodes"]],
        edges=[GraphEdgeResponse(**e) for e in serialized["edges"]],
        total_nodes=len(serialized["nodes"]),
        total_edges=len(serialized["edges"]),
        statistics=GraphStatisticsResponse(**serialized["statistics"]),
        cycles=[CircularDependencyResponse(**c) for c in serialized["cycles"]],
        warnings=[GraphWarningResponse(**w) for w in serialized["warnings"]],
    )


@router.get(
    "/analyses/{analysis_id}/graph",
    response_model=GraphResponse,
    status_code=status.HTTP_200_OK,
    summary="Get persisted dependency graph",
    description="Retrieve nodes, edges, statistics, cycles, and warnings for a built analysis graph.",
)
def get_graph_endpoint(
    analysis_id: int,
    node_type: str | None = Query(default=None, description="Filter nodes by node_type."),
    relationship_type: str | None = Query(
        default=None, description="Filter edges by relationship_type."
    ),
    limit: int = Query(default=1000, ge=1, le=5000, description="Max nodes/edges to return."),
    offset: int = Query(default=0, ge=0, description="Pagination offset."),
    db: Session = Depends(get_db),
) -> GraphResponse:
    """Return the persisted dependency graph with optional filtering and pagination."""
    analysis = _get_analysis_or_404(db, analysis_id)
    graph, warnings = _load_nx_graph_from_db(db, analysis)
    serialized = serialize_graph(graph, warnings=warnings)

    nodes = serialized["nodes"]
    edges = serialized["edges"]
    if node_type:
        nodes = [n for n in nodes if n.get("node_type") == node_type]
    if relationship_type:
        edges = [e for e in edges if e.get("relationship_type") == relationship_type]

    paged_nodes = nodes[offset : offset + limit]
    paged_edges = edges[offset : offset + limit]

    return GraphResponse(
        analysis_id=analysis.id,
        nodes=[GraphNodeResponse(**n) for n in paged_nodes],
        edges=[GraphEdgeResponse(**e) for e in paged_edges],
        total_nodes=len(nodes),
        total_edges=len(edges),
        statistics=GraphStatisticsResponse(**serialized["statistics"]),
        cycles=[CircularDependencyResponse(**c) for c in serialized["cycles"]],
        warnings=[GraphWarningResponse(**w) for w in serialized["warnings"]],
    )


@router.get(
    "/analyses/{analysis_id}/graph/statistics",
    response_model=GraphStatisticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get dependency graph statistics",
)
def get_graph_statistics_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> GraphStatisticsResponse:
    """Return directed graph metrics for an analysis."""
    analysis = _get_analysis_or_404(db, analysis_id)
    graph, _ = _load_nx_graph_from_db(db, analysis)
    cycles = detect_circular_dependencies(graph)
    stats = calculate_graph_statistics(graph, cycles)
    return GraphStatisticsResponse(**stats)


@router.get(
    "/analyses/{analysis_id}/graph/cycles",
    response_model=list[CircularDependencyResponse],
    status_code=status.HTTP_200_OK,
    summary="Get circular dependencies",
)
def get_graph_cycles_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> list[CircularDependencyResponse]:
    """Return detected circular import cycles for an analysis."""
    analysis = _get_analysis_or_404(db, analysis_id)
    graph, _ = _load_nx_graph_from_db(db, analysis)
    cycles = detect_circular_dependencies(graph)
    return [CircularDependencyResponse(**c) for c in cycles]


@router.get(
    "/analyses/{analysis_id}/graph/nodes/{node_id:path}/dependencies",
    response_model=GraphTraversalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get node dependencies",
)
def get_node_dependencies_endpoint(
    analysis_id: int,
    node_id: str,
    transitive: bool = Query(default=False, description="Traverse transitively."),
    depth: int = Query(default=3, ge=1, le=20, description="Max traversal depth."),
    relationship_type: list[str] | None = Query(
        default=None, description="Filter by relationship types."
    ),
    db: Session = Depends(get_db),
) -> GraphTraversalResponse:
    """Return direct or transitive outgoing dependencies of node_id."""
    analysis = _get_analysis_or_404(db, analysis_id)
    graph, _ = _load_nx_graph_from_db(db, analysis)
    resolved_id = _resolve_node_id(graph, node_id)
    rel_filter = set(relationship_type) if relationship_type else None

    if transitive:
        nodes = get_transitive_dependencies(
            graph, resolved_id, max_depth=depth, relationship_types=rel_filter
        )
    else:
        nodes = get_direct_dependencies(graph, resolved_id, relationship_types=rel_filter)

    return GraphTraversalResponse(
        analysis_id=analysis.id,
        node_id=resolved_id,
        direction="dependencies",
        transitive=transitive,
        max_depth=depth if transitive else 1,
        relationship_types=sorted(rel_filter) if rel_filter else [],
        total=len(nodes),
        nodes=[GraphNodeResponse(**n) for n in nodes],
    )


@router.get(
    "/analyses/{analysis_id}/graph/nodes/{node_id:path}/dependents",
    response_model=GraphTraversalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get node dependents",
)
def get_node_dependents_endpoint(
    analysis_id: int,
    node_id: str,
    transitive: bool = Query(default=False, description="Traverse transitively."),
    depth: int = Query(default=3, ge=1, le=20, description="Max traversal depth."),
    relationship_type: list[str] | None = Query(
        default=None, description="Filter by relationship types."
    ),
    db: Session = Depends(get_db),
) -> GraphTraversalResponse:
    """Return direct or transitive incoming dependents of node_id."""
    analysis = _get_analysis_or_404(db, analysis_id)
    graph, _ = _load_nx_graph_from_db(db, analysis)
    resolved_id = _resolve_node_id(graph, node_id)
    rel_filter = set(relationship_type) if relationship_type else None

    if transitive:
        nodes = get_transitive_dependents(
            graph, resolved_id, max_depth=depth, relationship_types=rel_filter
        )
    else:
        nodes = get_direct_dependents(graph, resolved_id, relationship_types=rel_filter)

    return GraphTraversalResponse(
        analysis_id=analysis.id,
        node_id=resolved_id,
        direction="dependents",
        transitive=transitive,
        max_depth=depth if transitive else 1,
        relationship_types=sorted(rel_filter) if rel_filter else [],
        total=len(nodes),
        nodes=[GraphNodeResponse(**n) for n in nodes],
    )


@router.get(
    "/analyses/{analysis_id}/graph/nodes/{node_id:path}",
    response_model=GraphNodeResponse,
    status_code=status.HTTP_200_OK,
    summary="Get graph node details",
)
def get_graph_node_endpoint(
    analysis_id: int,
    node_id: str,
    db: Session = Depends(get_db),
) -> GraphNodeResponse:
    """Return metadata for a specific node in the analysis dependency graph."""
    analysis = _get_analysis_or_404(db, analysis_id)
    graph, _ = _load_nx_graph_from_db(db, analysis)
    resolved_id = _resolve_node_id(graph, node_id)
    details = get_node_details(graph, resolved_id)
    return GraphNodeResponse(**(details or {}))
