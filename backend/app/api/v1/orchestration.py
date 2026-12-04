"""Analysis Orchestration Engine API endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.analyses import _build_analysis_response
from app.api.v1.graph import _load_nx_graph_from_db
from app.api.v1.impact import _serialize_finding, _stats_from_db_findings
from app.db.models import Analysis, AnalysisReport, AnalysisStatus, GraphNode, ImpactFinding, Repository
from app.db.session import get_db
from app.schemas.diff import DiffStatisticsResponse
from app.schemas.graph import GraphStatisticsResponse
from app.schemas.orchestration import (
    AnalysisReportResponse,
    CompleteAnalysisResponse,
    PipelineStartResponse,
    PipelineStatusResponse,
    RetryAnalysisResponse,
    RunAnalysisRequest,
    StageExecutionResponse,
)
from app.schemas.risk import RiskStatisticsResponse
from app.services.graph_service import calculate_graph_statistics, detect_circular_dependencies
from app.services.orchestration_service import (
    StageStatus,
    create_initial_pipeline_state,
    execute_analysis_pipeline,
    is_analysis_active,
)
from app.services.repository_service import RepositoryNotFoundError, get_repository_by_id
from app.services.risk_service import aggregate_analysis_risks

router = APIRouter()


def _parse_stages(state: dict[str, Any] | None) -> list[StageExecutionResponse]:
    raw_stages = (state or {}).get("stages", [])
    return [StageExecutionResponse(**s) for s in raw_stages]


@router.post(
    "/repositories/{repository_id}/run-analysis",
    response_model=PipelineStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start full analysis pipeline",
    description="Queue and execute the complete ChangeEcho AI analysis pipeline in sequence.",
    responses={
        404: {"description": "Repository not found."},
        409: {"description": "An analysis pipeline is already running for this repository."},
    },
)
def run_analysis_endpoint(
    repository_id: int,
    background_tasks: BackgroundTasks,
    payload: RunAnalysisRequest = RunAnalysisRequest(),
    db: Session = Depends(get_db),
) -> PipelineStartResponse:
    """Create a pipeline Analysis record and run all stages in the background."""
    try:
        repository: Repository = get_repository_by_id(db, repository_id)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    active_existing = list(
        db.execute(
            select(Analysis).where(
                Analysis.repository_id == repository.id,
                Analysis.status == AnalysisStatus.RUNNING,
            )
        )
        .scalars()
        .all()
    )
    if any(is_analysis_active(a.id) for a in active_existing) or active_existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An analysis pipeline is already running for this repository.",
        )

    params = payload.model_dump()
    initial_state = create_initial_pipeline_state(request_params=params)
    analysis = Analysis(
        repository_id=repository.id,
        status=AnalysisStatus.PENDING,
        base_commit=payload.base_commit,
        target_commit=payload.target_commit,
        current_stage="validate_readiness",
        progress_percentage=0.0,
        retry_count=0,
        pipeline_state_json=initial_state,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    bind = db.get_bind()
    background_tasks.add_task(execute_analysis_pipeline, analysis.id, bind)

    return PipelineStartResponse(
        analysis_id=analysis.id,
        repository_id=analysis.repository_id,
        status=analysis.status,
        current_stage=analysis.current_stage,
        progress_percentage=analysis.progress_percentage,
        retry_count=analysis.retry_count,
        stages=_parse_stages(analysis.pipeline_state_json),
    )


@router.get(
    "/analyses/{analysis_id}/status",
    response_model=PipelineStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Get analysis pipeline status",
)
def get_analysis_status_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> PipelineStatusResponse:
    """Return current pipeline status, progress percentage, stage breakdown, and warnings."""
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    state = analysis.pipeline_state_json or {}
    stages = _parse_stages(state)

    return PipelineStatusResponse(
        analysis_id=analysis.id,
        repository_id=analysis.repository_id,
        status=analysis.status,
        current_stage=analysis.current_stage,
        progress_percentage=analysis.progress_percentage,
        retry_count=analysis.retry_count,
        completed_stages=[s.stage_name for s in stages if s.status == StageStatus.COMPLETED.value],
        pending_stages=[s.stage_name for s in stages if s.status == StageStatus.PENDING.value],
        failed_stages=[s.stage_name for s in stages if s.status == StageStatus.FAILED.value],
        skipped_stages=[s.stage_name for s in stages if s.status == StageStatus.SKIPPED.value],
        stages=stages,
        warnings=list(state.get("warnings", [])),
        started_at=analysis.started_at,
        completed_at=analysis.completed_at,
    )


@router.get(
    "/analyses/{analysis_id}/complete",
    response_model=CompleteAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Get consolidated complete analysis output",
)
def get_complete_analysis_endpoint(
    analysis_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CompleteAnalysisResponse:
    """Return consolidated diff, graph, impact, evidence, risk, and report outputs."""
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    diff_resp = _build_analysis_response(analysis)
    paged_files = diff_resp.files[offset : offset + limit]

    graph_stats = GraphStatisticsResponse()
    has_graph = (
        db.execute(select(GraphNode.id).where(GraphNode.analysis_id == analysis.id).limit(1))
        .scalar_one_or_none()
        is not None
    )
    if has_graph:
        graph, _ = _load_nx_graph_from_db(db, analysis)
        cycles = detect_circular_dependencies(graph)
        graph_stats = GraphStatisticsResponse(**calculate_graph_statistics(graph, cycles))

    all_findings = list(
        db.execute(
            select(ImpactFinding)
            .where(ImpactFinding.analysis_id == analysis.id)
            .order_by(ImpactFinding.impact_score.desc(), ImpactFinding.id.asc())
        )
        .scalars()
        .all()
    )
    paged_findings = [_serialize_finding(f) for f in all_findings[offset : offset + limit]]

    ev_dist: dict[str, int] = {}
    confidences: list[float] = []
    risk_dist: dict[str, int] = {}
    risk_scores: list[float] = []
    low_conf_count = 0

    for f in all_findings:
        if f.evidence_strength:
            ev_dist[f.evidence_strength] = ev_dist.get(f.evidence_strength, 0) + 1
        if f.evidence_confidence_score is not None:
            confidences.append(f.evidence_confidence_score)
            if f.evidence_confidence_score < 55.0:
                low_conf_count += 1
        if f.risk_level:
            risk_dist[f.risk_level] = risk_dist.get(f.risk_level, 0) + 1
        if f.risk_score is not None:
            risk_scores.append(f.risk_score)

    avg_conf = round(sum(confidences) / len(confidences), 2) if confidences else 0.0
    avg_risk = round(sum(risk_scores) / len(risk_scores), 2) if risk_scores else 0.0
    max_risk = max(risk_scores) if risk_scores else 0.0

    risk_stats = RiskStatisticsResponse(
        total_findings=len(all_findings),
        risk_distribution=risk_dist,
        evidence_quality_distribution=ev_dist,
        average_risk_score=avg_risk,
        highest_risk_score=max_risk,
        average_evidence_confidence=avg_conf,
        low_confidence_findings_count=low_conf_count,
    )

    report_row = db.execute(
        select(AnalysisReport)
        .where(AnalysisReport.analysis_id == analysis.id)
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    report_resp = (
        AnalysisReportResponse(
            id=report_row.id,
            analysis_id=report_row.analysis_id,
            summary=report_row.summary,
            risk_score=report_row.risk_score,
            report_json=report_row.report_json,
            created_at=report_row.created_at,
        )
        if report_row is not None
        else None
    )

    state = analysis.pipeline_state_json or {}
    return CompleteAnalysisResponse(
        analysis_id=analysis.id,
        repository_id=analysis.repository_id,
        status=analysis.status,
        progress_percentage=analysis.progress_percentage,
        change_statistics=diff_resp.statistics,
        changed_files=paged_files,
        total_changed_files=len(diff_resp.files),
        graph_statistics=graph_stats,
        impact_findings=paged_findings,
        total_impact_findings=len(all_findings),
        evidence_quality_summary={
            "average_confidence_score": avg_conf,
            "distribution": ev_dist,
            "low_confidence_count": low_conf_count,
        },
        risk_statistics=risk_stats,
        report=report_resp,
        warnings=list(state.get("warnings", [])),
    )


@router.post(
    "/analyses/{analysis_id}/retry",
    response_model=RetryAnalysisResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry failed or interrupted analysis pipeline",
    responses={
        400: {"description": "Completed analysis cannot be retried."},
        404: {"description": "Analysis not found."},
        409: {"description": "Analysis is already running."},
    },
)
def retry_analysis_endpoint(
    analysis_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> RetryAnalysisResponse:
    """Resume a failed or partially completed pipeline from its first incomplete stage."""
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    if analysis.status == AnalysisStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Analysis is already completed and does not need to be retried.",
        )

    if analysis.status == AnalysisStatus.RUNNING or is_analysis_active(analysis.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analysis pipeline is currently running.",
        )

    state = dict(analysis.pipeline_state_json or create_initial_pipeline_state())
    stages: list[dict[str, Any]] = [dict(s) for s in state.get("stages", [])]

    preserved: list[str] = []
    resumed_from: str | None = None
    for s in stages:
        if s["status"] == StageStatus.COMPLETED.value:
            preserved.append(s["stage_name"])
        else:
            if resumed_from is None:
                resumed_from = s["stage_name"]
            s["status"] = StageStatus.PENDING.value
            s["error"] = None
            s["started_at"] = None
            s["completed_at"] = None
            s["duration_seconds"] = None

    state["stages"] = stages
    analysis.pipeline_state_json = state
    analysis.status = AnalysisStatus.PENDING
    analysis.current_stage = resumed_from
    analysis.completed_at = None
    analysis.retry_count += 1
    db.commit()
    db.refresh(analysis)

    bind = db.get_bind()
    background_tasks.add_task(execute_analysis_pipeline, analysis.id, bind)

    return RetryAnalysisResponse(
        analysis_id=analysis.id,
        status=analysis.status,
        retry_count=analysis.retry_count,
        resumed_from_stage=resumed_from,
        preserved_stages=preserved,
        stages=_parse_stages(analysis.pipeline_state_json),
    )
