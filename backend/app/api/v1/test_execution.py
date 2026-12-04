"""API routes for controlled Test Execution Engine foundation (no code execution)."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import get_db
from app.schemas.test_execution import (
    TestExecutionListResponse,
    TestExecutionRequest,
    TestExecutionResponse,
    TestExecutionResultsResponse,
    TestExecutionStatus,
)
from app.services.execution_approval_service import (
    DuplicateExecutionRequestError,
    ExecutionAnalysisNotFoundError,
    ExecutionApprovalError,
    ExecutionOwnershipError,
    ExecutionValidationError,
)
from app.services.test_execution_service import (
    DuplicateActiveExecutionRunError,
    ExecutionNotFoundError,
    InvalidExecutionTransitionError,
    SandboxDisabledError,
    cancel_execution,
    create_execution_request,
    get_execution_by_id,
    get_execution_results,
    list_executions_for_analysis,
    start_execution,
)

router = APIRouter()


@router.post(
    "/analyses/{analysis_id}/test-executions",
    response_model=TestExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create and queue an approved test execution request",
    responses={
        400: {"description": "Invalid execution request, unsafe code, or limit violation."},
        403: {"description": "Missing explicit approval, review acknowledgment, or ownership."},
        404: {"description": "Analysis not found."},
        409: {"description": "Duplicate active execution request already exists."},
    },
)
def create_test_execution_endpoint(
    analysis_id: int,
    payload: TestExecutionRequest,
    db: Session = Depends(get_db),
) -> TestExecutionResponse:
    """Validate approval/safety and queue a test execution request (never executes code)."""
    try:
        return create_execution_request(db, analysis_id, payload)
    except ExecutionAnalysisNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (ExecutionApprovalError, ExecutionOwnershipError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ExecutionValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DuplicateExecutionRequestError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/analyses/{analysis_id}/test-executions",
    response_model=TestExecutionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List test execution history for an analysis",
    responses={404: {"description": "Analysis not found."}},
)
def list_test_executions_endpoint(
    analysis_id: int,
    status_filter: TestExecutionStatus | None = Query(
        default=None, alias="status", description="Filter by execution status."
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TestExecutionListResponse:
    """Return paginated test execution history for an analysis."""
    try:
        return list_executions_for_analysis(
            db,
            analysis_id,
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
    except ExecutionAnalysisNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/test-executions/{execution_id}",
    response_model=TestExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get test execution details by ID",
    responses={404: {"description": "Test execution not found."}},
)
def get_test_execution_endpoint(
    execution_id: int,
    db: Session = Depends(get_db),
) -> TestExecutionResponse:
    """Return lifecycle details for a single TestExecution record."""
    try:
        return get_execution_by_id(db, execution_id)
    except ExecutionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/test-executions/{execution_id}/run",
    response_model=TestExecutionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start Docker sandbox execution for an approved, queued request",
    responses={
        404: {"description": "Test execution not found."},
        409: {"description": "Execution is not in queued state or is already running."},
        503: {"description": "Docker sandbox execution is disabled."},
    },
)
def run_test_execution_endpoint(
    execution_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> TestExecutionResponse:
    """Trigger isolated Docker sandbox execution in the background for a queued request."""
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())
    try:
        return start_execution(
            db,
            execution_id,
            background_tasks=background_tasks,
            session_factory=session_factory,
        )
    except ExecutionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (InvalidExecutionTransitionError, DuplicateActiveExecutionRunError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except SandboxDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.post(
    "/test-executions/{execution_id}/cancel",
    response_model=TestExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel an eligible pending, queued, or running test execution",
    responses={
        404: {"description": "Test execution not found."},
        409: {"description": "Execution is not in a cancellable pending, queued, or running state."},
    },
)
def cancel_test_execution_endpoint(
    execution_id: int,
    reason: str | None = Query(default=None, max_length=500),
    db: Session = Depends(get_db),
) -> TestExecutionResponse:
    """Cancel a pending or queued test execution request."""
    try:
        return cancel_execution(db, execution_id, reason=reason)
    except ExecutionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidExecutionTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/test-executions/{execution_id}/results",
    response_model=TestExecutionResultsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get persisted test execution results and logs",
    responses={404: {"description": "Test execution not found."}},
)
def get_test_execution_results_endpoint(
    execution_id: int,
    db: Session = Depends(get_db),
) -> TestExecutionResultsResponse:
    """Return persisted TestResult items and lifecycle logs for an execution."""
    try:
        return get_execution_results(db, execution_id)
    except ExecutionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
