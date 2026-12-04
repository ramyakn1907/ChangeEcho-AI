"""API endpoints for Test Execution Orchestration & Parallel Execution Management."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis
from app.db.session import get_db
from app.schemas.execution_orchestration import (
    ExecutionBatch,
    ExecutionCancellationResponse,
    ExecutionOrchestrationListResponse,
    ExecutionOrchestrationRequest,
    ExecutionOrchestrationResponse,
    ExecutionProgress,
)
from app.services.execution_orchestration_service import (
    OrchestrationNotFoundError,
    OrchestrationRetryError,
    OrchestrationSandboxUnavailableError,
    OrchestrationValidationError,
    cancel_orchestration,
    create_orchestration,
    get_orchestration_by_id,
    get_orchestration_status,
    list_orchestrations_for_analysis,
    retry_failed_tests,
    start_orchestration,
)

router = APIRouter()


class ExecutionBatchesListResponse(BaseModel):
    orchestration_id: int
    total: int
    items: list[ExecutionBatch]


@router.post(
    "/regression-plans/{plan_id}/orchestrate",
    response_model=ExecutionOrchestrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an execution orchestration from a validated regression plan",
    responses={
        400: {"description": "Invalid orchestration request or empty regression plan."},
        404: {"description": "Regression plan not found."},
    },
)
def orchestrate_regression_plan_endpoint(
    plan_id: int,
    payload: ExecutionOrchestrationRequest,
    db: Session = Depends(get_db),
) -> ExecutionOrchestrationResponse:
    """Validate explicit per-test approvals and create execution batches."""
    try:
        return create_orchestration(db, plan_id, payload)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrchestrationValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/orchestrations/{orchestration_id}/start",
    response_model=ExecutionOrchestrationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start execution of an orchestration after verifying sandbox readiness",
    responses={
        400: {"description": "No approved tests to run."},
        404: {"description": "Orchestration not found."},
        503: {"description": "Docker sandbox is unavailable or disabled."},
    },
)
def start_orchestration_endpoint(
    orchestration_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> ExecutionOrchestrationResponse:
    """Verify sandbox readiness and start orchestration batches in the background."""
    from app.sandbox.config import load_sandbox_config
    from app.sandbox.health import check_sandbox_readiness

    cfg = load_sandbox_config()
    readiness = check_sandbox_readiness(config=cfg)
    if not readiness.ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Docker sandbox is not ready: {readiness.detail}",
        )

    try:
        current = get_orchestration_by_id(db, orchestration_id, config=cfg)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if current.progress.approved_tests == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Orchestration {orchestration_id} has 0 approved tests.",
        )

    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())

    def _bg_worker() -> None:
        bg_db = session_factory()
        try:
            start_orchestration(bg_db, orchestration_id, session_factory=session_factory, config=cfg)
        finally:
            bg_db.close()

    background_tasks.add_task(_bg_worker)
    return current


@router.get(
    "/orchestrations/{orchestration_id}",
    response_model=ExecutionOrchestrationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve execution orchestration details",
    responses={404: {"description": "Orchestration not found."}},
)
def get_orchestration_endpoint(
    orchestration_id: int,
    db: Session = Depends(get_db),
) -> ExecutionOrchestrationResponse:
    """Return full orchestration details including batches and blocked tests."""
    try:
        return get_orchestration_by_id(db, orchestration_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/orchestrations/{orchestration_id}/status",
    response_model=ExecutionProgress,
    status_code=status.HTTP_200_OK,
    summary="Retrieve current orchestration progress and status",
    responses={404: {"description": "Orchestration not found."}},
)
def get_orchestration_status_endpoint(
    orchestration_id: int,
    db: Session = Depends(get_db),
) -> ExecutionProgress:
    """Return real-time execution progress computed from persisted TestExecution rows."""
    try:
        return get_orchestration_status(db, orchestration_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/orchestrations/{orchestration_id}/batches",
    response_model=ExecutionBatchesListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve execution batches for an orchestration",
    responses={404: {"description": "Orchestration not found."}},
)
def get_orchestration_batches_endpoint(
    orchestration_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ExecutionBatchesListResponse:
    """Return paginated execution batches for orchestration_id."""
    try:
        resp = get_orchestration_by_id(db, orchestration_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ExecutionBatchesListResponse(
        orchestration_id=orchestration_id,
        total=len(resp.batches),
        items=resp.batches[offset : offset + limit],
    )


@router.post(
    "/orchestrations/{orchestration_id}/cancel",
    response_model=ExecutionCancellationResponse,
    status_code=status.HTTP_200_OK,
    summary="Idempotently cancel an execution orchestration",
    responses={404: {"description": "Orchestration not found."}},
)
def cancel_orchestration_endpoint(
    orchestration_id: int,
    reason: str | None = Query(default=None, max_length=500),
    db: Session = Depends(get_db),
) -> ExecutionCancellationResponse:
    """Cancel pending/running executions and preserve completed results."""
    try:
        return cancel_orchestration(db, orchestration_id, reason=reason)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/orchestrations/{orchestration_id}/retry-failed",
    response_model=ExecutionOrchestrationResponse,
    status_code=status.HTTP_200_OK,
    summary="Create and run controlled retries for eligible failed executions",
    responses={
        404: {"description": "Orchestration not found."},
        409: {"description": "Retry disallowed by policy, limit, or failure type."},
    },
)
def retry_failed_orchestration_endpoint(
    orchestration_id: int,
    db: Session = Depends(get_db),
) -> ExecutionOrchestrationResponse:
    """Retry eligible failed executions according to the orchestration retry policy."""
    try:
        return retry_failed_tests(db, orchestration_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OrchestrationRetryError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/analyses/{analysis_id}/orchestrations",
    response_model=ExecutionOrchestrationListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve orchestration history for an analysis",
    responses={404: {"description": "Analysis not found."}},
)
def list_analysis_orchestrations_endpoint(
    analysis_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ExecutionOrchestrationListResponse:
    """Return paginated execution orchestrations for analysis_id."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return list_orchestrations_for_analysis(db, analysis_id, limit=limit, offset=offset)
