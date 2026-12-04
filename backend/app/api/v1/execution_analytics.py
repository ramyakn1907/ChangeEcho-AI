"""API endpoints for Execution Analytics & Historical Regression Intelligence."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.schemas import AgentExecutionRequest, AgentStatus, AgentTaskInput
from app.db.models import Analysis, Repository
from app.db.session import get_db
from app.schemas.execution_analytics import (
    AnalyticsPeriod,
    AnalyticsReportPersistedResponse,
    ExecutionAnalyticsRequest,
    ExecutionAnalyticsResponse,
    FailureTrendMetric,
    FlakyTestCandidate,
    HistoricalComparison,
    RegressionPattern,
    TestReliabilityMetrics,
)
from app.services.agent_execution_service import execute_agents_for_analysis
from app.services.execution_analytics_orchestration_service import (
    ExecutionAnalyticsReportNotFoundError,
    compute_repository_analytics,
    get_analytics_report_by_id,
    get_latest_analytics_for_analysis,
)
from app.services.execution_analytics_service import (
    compare_execution_periods,
    get_historical_executions,
)

router = APIRouter()


class FlakyTestsListResponse(BaseModel):
    repository_id: int
    total: int
    items: list[FlakyTestCandidate]


class RegressionPatternsListResponse(BaseModel):
    repository_id: int
    total: int
    items: list[RegressionPattern]


class TestReliabilityListResponse(BaseModel):
    repository_id: int
    total: int
    items: list[TestReliabilityMetrics]


class ComparePeriodsRequest(BaseModel):
    baseline_analysis_id: Optional[int] = None
    current_analysis_id: Optional[int] = None
    baseline_orchestration_id: Optional[int] = None
    current_orchestration_id: Optional[int] = None
    baseline_start_date: Optional[datetime] = None
    baseline_end_date: Optional[datetime] = None
    current_start_date: Optional[datetime] = None
    current_end_date: Optional[datetime] = None


def _ensure_analysis(db: Session, analysis_id: int) -> Analysis:
    row = db.get(Analysis, analysis_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return row


def _ensure_repository(db: Session, repository_id: int) -> Repository:
    row = db.get(Repository, repository_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository with id {repository_id} was not found.",
        )
    return row


@router.post(
    "/analyses/{analysis_id}/execution-analytics",
    response_model=AnalyticsReportPersistedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist execution analytics for an analysis",
    responses={404: {"description": "Analysis not found."}},
)
async def create_execution_analytics_endpoint(
    analysis_id: int,
    payload: Optional[ExecutionAnalyticsRequest] = Body(default=None),
    db: Session = Depends(get_db),
) -> AnalyticsReportPersistedResponse:
    _ensure_analysis(db, analysis_id)
    req = payload or ExecutionAnalyticsRequest()

    summary = await execute_agents_for_analysis(
        db=db,
        analysis_id=analysis_id,
        requests=[
            AgentExecutionRequest(
                agent_name="execution_analytics",
                task_input=AgentTaskInput(
                    task_type="execution_analytics",
                    parameters=req.model_dump(mode="json"),
                ),
            )
        ],
    )
    if not summary.results or summary.results[0].status != AgentStatus.SUCCESS:
        err = summary.results[0].errors if summary.results else ["Unknown agent failure"]
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Execution analytics failed: {err}",
        )
    return get_latest_analytics_for_analysis(db, analysis_id)


@router.get(
    "/analyses/{analysis_id}/execution-analytics",
    response_model=AnalyticsReportPersistedResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve latest persisted execution analytics report for an analysis",
    responses={404: {"description": "Analysis or analytics report not found."}},
)
def get_execution_analytics_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> AnalyticsReportPersistedResponse:
    _ensure_analysis(db, analysis_id)
    try:
        return get_latest_analytics_for_analysis(db, analysis_id)
    except ExecutionAnalyticsReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/execution-analytics/{report_id}",
    response_model=AnalyticsReportPersistedResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a complete persisted execution analytics report by ID",
    responses={404: {"description": "Analytics report not found."}},
)
def get_execution_analytics_by_id_endpoint(
    report_id: int,
    db: Session = Depends(get_db),
) -> AnalyticsReportPersistedResponse:
    try:
        return get_analytics_report_by_id(db, report_id)
    except ExecutionAnalyticsReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/repositories/{repository_id}/execution-analytics",
    response_model=ExecutionAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve repository-wide historical execution analytics",
    responses={404: {"description": "Repository not found."}},
)
def get_repository_execution_analytics_endpoint(
    repository_id: int,
    period: AnalyticsPeriod = Query(default=AnalyticsPeriod.ALL_TIME),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ExecutionAnalyticsResponse:
    _ensure_repository(db, repository_id)
    req = ExecutionAnalyticsRequest(period=period, start_date=start_date, end_date=end_date)
    return compute_repository_analytics(db, repository_id, req)


@router.get(
    "/repositories/{repository_id}/flaky-tests",
    response_model=FlakyTestsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve potential flaky-test candidates for a repository",
    responses={404: {"description": "Repository not found."}},
)
def get_repository_flaky_tests_endpoint(
    repository_id: int,
    min_observations: int = Query(default=5, ge=2, le=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> FlakyTestsListResponse:
    _ensure_repository(db, repository_id)
    analytics = compute_repository_analytics(
        db, repository_id, ExecutionAnalyticsRequest(min_flaky_observations=min_observations)
    )
    items = analytics.flaky_test_candidates
    return FlakyTestsListResponse(
        repository_id=repository_id,
        total=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/repositories/{repository_id}/regression-patterns",
    response_model=RegressionPatternsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve historical regression patterns for a repository",
    responses={404: {"description": "Repository not found."}},
)
def get_repository_regression_patterns_endpoint(
    repository_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RegressionPatternsListResponse:
    _ensure_repository(db, repository_id)
    items = compute_repository_analytics(db, repository_id).regression_patterns
    return RegressionPatternsListResponse(
        repository_id=repository_id,
        total=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/repositories/{repository_id}/test-reliability",
    response_model=TestReliabilityListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve test reliability metrics for a repository",
    responses={404: {"description": "Repository not found."}},
)
def get_repository_test_reliability_endpoint(
    repository_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TestReliabilityListResponse:
    _ensure_repository(db, repository_id)
    items = compute_repository_analytics(db, repository_id).reliability_metrics
    return TestReliabilityListResponse(
        repository_id=repository_id,
        total=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/repositories/{repository_id}/execution-trends",
    response_model=FailureTrendMetric,
    status_code=status.HTTP_200_OK,
    summary="Retrieve execution failure trends for a repository",
    responses={404: {"description": "Repository not found."}},
)
def get_repository_execution_trends_endpoint(
    repository_id: int,
    period: AnalyticsPeriod = Query(default=AnalyticsPeriod.ALL_TIME),
    db: Session = Depends(get_db),
) -> FailureTrendMetric:
    _ensure_repository(db, repository_id)
    return compute_repository_analytics(
        db, repository_id, ExecutionAnalyticsRequest(period=period)
    ).failure_trend


@router.post(
    "/repositories/{repository_id}/execution-analytics/compare",
    response_model=HistoricalComparison,
    status_code=status.HTTP_200_OK,
    summary="Compare two historical runs, orchestrations, or periods",
    responses={404: {"description": "Repository not found."}},
)
def compare_repository_executions_endpoint(
    repository_id: int,
    payload: ComparePeriodsRequest,
    db: Session = Depends(get_db),
) -> HistoricalComparison:
    _ensure_repository(db, repository_id)
    baseline = get_historical_executions(
        db,
        repository_id=repository_id,
        analysis_id=payload.baseline_analysis_id,
        orchestration_id=payload.baseline_orchestration_id,
        period=AnalyticsPeriod.CUSTOM if (payload.baseline_start_date or payload.baseline_end_date) else AnalyticsPeriod.ALL_TIME,
        start_date=payload.baseline_start_date,
        end_date=payload.baseline_end_date,
    )
    current = get_historical_executions(
        db,
        repository_id=repository_id,
        analysis_id=payload.current_analysis_id,
        orchestration_id=payload.current_orchestration_id,
        period=AnalyticsPeriod.CUSTOM if (payload.current_start_date or payload.current_end_date) else AnalyticsPeriod.ALL_TIME,
        start_date=payload.current_start_date,
        end_date=payload.current_end_date,
    )
    return compare_execution_periods(baseline, current)
