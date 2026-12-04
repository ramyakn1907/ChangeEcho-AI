"""Evidence-Based Code Impact Analysis API endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.v1.graph import _load_nx_graph_from_db
from app.db.models import (
    Analysis,
    AnalysisStatus,
    EvidenceRecord,
    GraphNode,
    ImpactFinding,
    ImpactLevel,
)
from app.db.session import get_db
from app.schemas.impact import (
    ImpactAnalysisResponse,
    ImpactEvidenceResponse,
    ImpactFindingResponse,
    ImpactPathResponse,
    ImpactStatisticsResponse,
    ImpactWarningResponse,
)
from app.services.impact_service import (
    ImpactFindingSpec,
    analyze_change_impact,
    calculate_impact_statistics,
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


def _get_finding_or_404(db: Session, analysis_id: int, finding_id: int) -> ImpactFinding:
    finding = db.execute(
        select(ImpactFinding).where(
            ImpactFinding.id == finding_id,
            ImpactFinding.analysis_id == analysis_id,
        )
    ).scalar_one_or_none()
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Impact finding with id {finding_id} was not found for analysis {analysis_id}.",
        )
    return finding


def _serialize_finding(finding: ImpactFinding) -> ImpactFindingResponse:
    return ImpactFindingResponse(
        id=finding.id,
        analysis_id=finding.analysis_id,
        origin_node_id=finding.origin_node_id,
        affected_node_id=finding.affected_node_id,
        affected_component=finding.affected_component,
        affected_file_path=finding.affected_file_path,
        affected_symbol=finding.affected_symbol,
        impact_score=finding.impact_score,
        severity=finding.impact_level,
        impact_type=finding.impact_type,
        dependency_distance=finding.dependency_distance,
        confidence=finding.confidence,
        explanation=finding.explanation,
        evidence_reference=finding.evidence_reference,
        impact_path=ImpactPathResponse(**(finding.impact_path_json or {})),
        metadata=dict(finding.metadata_json or {}),
        created_at=finding.created_at,
    )


def _stats_from_db_findings(findings: list[ImpactFinding]) -> ImpactStatisticsResponse:
    specs = [
        ImpactFindingSpec(
            origin_node_id=f.origin_node_id or "",
            affected_node_id=f.affected_node_id or "",
            affected_component=f.affected_component,
            affected_file_path=f.affected_file_path,
            affected_symbol=f.affected_symbol,
            impact_score=f.impact_score,
            severity=f.impact_level,
            impact_type=f.impact_type,
            dependency_distance=f.dependency_distance,
            resolution_status=str((f.metadata_json or {}).get("resolution_status", "resolved")),
            confidence=f.confidence,
            explanation=f.explanation,
            evidence_reference=f.evidence_reference,
            impact_path=dict(f.impact_path_json or {}),
            metadata=dict(f.metadata_json or {}),
        )
        for f in findings
    ]
    return ImpactStatisticsResponse(**calculate_impact_statistics(specs))


@router.post(
    "/analyses/{analysis_id}/analyze-impact",
    response_model=ImpactAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run evidence-based impact analysis",
    description="Analyze changed files/symbols against the persisted dependency graph and store findings and evidence.",
    responses={
        400: {"description": "Prerequisite change analysis or dependency graph is missing."},
        404: {"description": "Analysis not found."},
    },
)
def analyze_impact_endpoint(
    analysis_id: int,
    max_depth: int = Query(default=4, ge=1, le=15, description="Max dependency traversal depth."),
    db: Session = Depends(get_db),
) -> ImpactAnalysisResponse:
    """Execute deterministic impact analysis and persist ImpactFinding + EvidenceRecord rows."""
    analysis = _get_analysis_or_404(db, analysis_id)

    if analysis.status != AnalysisStatus.COMPLETED or analysis.diff_metadata is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Change analysis must be completed before running impact analysis.",
        )

    has_graph = (
        db.execute(select(GraphNode.id).where(GraphNode.analysis_id == analysis.id).limit(1))
        .scalar_one_or_none()
        is not None
    )
    if not has_graph:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dependency graph must be built before running impact analysis.",
        )

    graph, _ = _load_nx_graph_from_db(db, analysis)

    changed_files_payload: list[dict[str, Any]] = []
    for cf in analysis.changed_files:
        changed_files_payload.append(
            {
                "file_path": cf.file_path,
                "change_type": cf.change_type.value,
                "symbols": [
                    {
                        "symbol_name": sym.symbol_name,
                        "qualified_name": sym.qualified_name,
                        "symbol_type": sym.symbol_type,
                        "symbol_change_type": sym.symbol_change_type,
                        "signature_changed": sym.signature_changed,
                        "start_line": sym.start_line,
                        "end_line": sym.end_line,
                        "old_start_line": sym.old_start_line,
                        "old_end_line": sym.old_end_line,
                    }
                    for sym in cf.changed_symbols
                ],
            }
        )

    finding_specs, stats, warnings = analyze_change_impact(
        graph=graph,
        changed_files=changed_files_payload,
        analysis_id=analysis.id,
        max_depth=max_depth,
    )

    # Replace previous findings & evidence atomically to prevent duplicates on repeated runs
    db.execute(delete(EvidenceRecord).where(EvidenceRecord.analysis_id == analysis.id))
    db.execute(delete(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id))
    db.flush()

    persisted_findings: list[ImpactFinding] = []
    for spec in finding_specs:
        finding_row = ImpactFinding(
            analysis_id=analysis.id,
            origin_node_id=spec.origin_node_id,
            affected_node_id=spec.affected_node_id,
            affected_component=spec.affected_component,
            affected_file_path=spec.affected_file_path,
            affected_symbol=spec.affected_symbol,
            impact_score=spec.impact_score,
            impact_level=spec.severity,
            impact_type=spec.impact_type,
            dependency_distance=spec.dependency_distance,
            confidence=spec.confidence,
            explanation=spec.explanation,
            evidence_reference=spec.evidence_reference,
            impact_path_json=spec.impact_path,
            metadata_json={
                **spec.metadata,
                "resolution_status": spec.resolution_status,
            },
        )
        db.add(finding_row)
        db.flush()

        for ev in spec.evidence_items:
            db.add(
                EvidenceRecord(
                    analysis_id=analysis.id,
                    finding_id=finding_row.id,
                    source_type=ev["source_type"],
                    source_reference=ev["source_reference"],
                    content=ev["content"],
                    confidence=ev["confidence"],
                    metadata_json=ev["metadata"],
                )
            )
        persisted_findings.append(finding_row)

    meta = dict(analysis.diff_metadata or {})
    meta["impact_warnings"] = warnings
    analysis.diff_metadata = meta
    db.commit()
    for row in persisted_findings:
        db.refresh(row)

    return ImpactAnalysisResponse(
        analysis_id=analysis.id,
        total_findings=len(persisted_findings),
        statistics=ImpactStatisticsResponse(**stats),
        findings=[_serialize_finding(f) for f in persisted_findings],
        warnings=[ImpactWarningResponse(**w) for w in warnings],
    )


@router.get(
    "/analyses/{analysis_id}/impact",
    response_model=ImpactAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="List impact findings for an analysis",
)
def list_impact_findings_endpoint(
    analysis_id: int,
    severity: ImpactLevel | None = Query(default=None, description="Filter by severity level."),
    impact_type: str | None = Query(
        default=None, description="Filter by impact type (direct, indirect, unresolved)."
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ImpactAnalysisResponse:
    """Return persisted impact findings with filtering and pagination."""
    analysis = _get_analysis_or_404(db, analysis_id)
    all_findings = list(
        db.execute(
            select(ImpactFinding)
            .where(ImpactFinding.analysis_id == analysis.id)
            .order_by(ImpactFinding.impact_score.desc(), ImpactFinding.id.asc())
        )
        .scalars()
        .all()
    )

    filtered = all_findings
    if severity is not None:
        filtered = [f for f in filtered if f.impact_level == severity]
    if impact_type is not None:
        filtered = [f for f in filtered if f.impact_type == impact_type]

    paged = filtered[offset : offset + limit]
    warnings = list((analysis.diff_metadata or {}).get("impact_warnings", []))

    return ImpactAnalysisResponse(
        analysis_id=analysis.id,
        total_findings=len(filtered),
        statistics=_stats_from_db_findings(all_findings),
        findings=[_serialize_finding(f) for f in paged],
        warnings=[ImpactWarningResponse(**w) for w in warnings],
    )


@router.get(
    "/analyses/{analysis_id}/impact/statistics",
    response_model=ImpactStatisticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get impact analysis statistics",
)
def get_impact_statistics_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> ImpactStatisticsResponse:
    """Return aggregate statistics derived from persisted impact findings."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = list(
        db.execute(select(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id))
        .scalars()
        .all()
    )
    return _stats_from_db_findings(findings)


@router.get(
    "/analyses/{analysis_id}/impact/{finding_id}",
    response_model=ImpactFindingResponse,
    status_code=status.HTTP_200_OK,
    summary="Get impact finding details",
)
def get_impact_finding_endpoint(
    analysis_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
) -> ImpactFindingResponse:
    """Return a single impact finding by ID."""
    _get_analysis_or_404(db, analysis_id)
    finding = _get_finding_or_404(db, analysis_id, finding_id)
    return _serialize_finding(finding)


@router.get(
    "/analyses/{analysis_id}/impact/{finding_id}/evidence",
    response_model=list[ImpactEvidenceResponse],
    status_code=status.HTTP_200_OK,
    summary="Get evidence records for an impact finding",
)
def get_impact_finding_evidence_endpoint(
    analysis_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
) -> list[ImpactEvidenceResponse]:
    """Return traceable evidence records for a specific finding."""
    _get_analysis_or_404(db, analysis_id)
    finding = _get_finding_or_404(db, analysis_id, finding_id)
    return [
        ImpactEvidenceResponse(
            id=ev.id,
            source_type=ev.source_type,
            source_reference=ev.source_reference,
            content=ev.content,
            confidence=ev.confidence,
            metadata=dict(ev.metadata_json or {}),
            created_at=ev.created_at,
        )
        for ev in finding.evidence_records
    ]


@router.get(
    "/analyses/{analysis_id}/impact/{finding_id}/path",
    response_model=ImpactPathResponse,
    status_code=status.HTTP_200_OK,
    summary="Get dependency path for an impact finding",
)
def get_impact_finding_path_endpoint(
    analysis_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
) -> ImpactPathResponse:
    """Return the traced dependency path for a specific finding."""
    _get_analysis_or_404(db, analysis_id)
    finding = _get_finding_or_404(db, analysis_id, finding_id)
    return ImpactPathResponse(**(finding.impact_path_json or {}))
