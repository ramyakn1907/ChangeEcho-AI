"""API endpoints for Execution Results Analysis & Intelligent Test Reporting."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.agents.schemas import AgentExecutionRequest, AgentStatus, AgentTaskInput
from app.db.models import Analysis, TestExecution
from app.db.session import get_db
from app.schemas.execution_analysis import (
    ExecutionRecommendation,
    ExecutionReport,
    ExecutionReportListResponse,
    TestFailureAnalysis,
)
from app.services.agent_execution_service import execute_agents_for_analysis
from app.services.execution_analysis_service import (
    ExecutionReportNotFoundError,
    get_execution_report_by_id,
    get_latest_report_for_execution,
    list_execution_reports_for_analysis,
)

router = APIRouter()


@router.post(
    "/test-executions/{execution_id}/analyze",
    response_model=ExecutionReport,
    status_code=status.HTTP_201_CREATED,
    summary="Analyze persisted test execution results and generate a report",
    responses={404: {"description": "Test execution not found."}},
)
async def analyze_test_execution_endpoint(
    execution_id: int,
    db: Session = Depends(get_db),
) -> ExecutionReport:
    """Run ExecutionResultsAgent on a persisted TestExecution and persist the ExecutionReport."""
    execution = db.get(TestExecution, execution_id)
    if execution is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Test execution {execution_id} was not found.",
        )

    summary = await execute_agents_for_analysis(
        db=db,
        analysis_id=execution.analysis_id,
        requests=[
            AgentExecutionRequest(
                agent_name="execution_results",
                task_input=AgentTaskInput(
                    task_type="execution_results_analysis",
                    parameters={
                        "analysis_id": execution.analysis_id,
                        "execution_id": execution_id,
                    },
                ),
            )
        ],
    )
    if not summary.results or summary.results[0].status != AgentStatus.SUCCESS:
        err = summary.results[0].errors if summary.results else ["Unknown agent failure"]
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Execution results analysis failed: {err}",
        )
    return get_latest_report_for_execution(db, execution_id)


@router.get(
    "/test-executions/{execution_id}/analysis",
    response_model=ExecutionReport,
    status_code=status.HTTP_200_OK,
    summary="Get latest execution results analysis report for a TestExecution",
    responses={404: {"description": "Test execution or report not found."}},
)
def get_test_execution_analysis_endpoint(
    execution_id: int,
    db: Session = Depends(get_db),
) -> ExecutionReport:
    """Retrieve the latest persisted execution analysis report for execution_id."""
    try:
        return get_latest_report_for_execution(db, execution_id)
    except ExecutionReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/analyses/{analysis_id}/execution-reports",
    response_model=ExecutionReportListResponse,
    status_code=status.HTTP_200_OK,
    summary="List persisted execution reports for an analysis",
    responses={404: {"description": "Analysis not found."}},
)
def list_execution_reports_endpoint(
    analysis_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ExecutionReportListResponse:
    """Return paginated execution reports for analysis_id."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return list_execution_reports_for_analysis(db, analysis_id, limit=limit, offset=offset)


@router.get(
    "/execution-reports/{report_id}",
    response_model=ExecutionReport,
    status_code=status.HTTP_200_OK,
    summary="Get a complete execution analysis report by ID",
    responses={404: {"description": "Execution report not found."}},
)
def get_execution_report_endpoint(
    report_id: int,
    db: Session = Depends(get_db),
) -> ExecutionReport:
    """Return a single complete persisted ExecutionReport."""
    try:
        return get_execution_report_by_id(db, report_id)
    except ExecutionReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/execution-reports/{report_id}/failures",
    response_model=list[TestFailureAnalysis],
    status_code=status.HTTP_200_OK,
    summary="Get failure analyses and classifications for an execution report",
    responses={404: {"description": "Execution report not found."}},
)
def get_execution_report_failures_endpoint(
    report_id: int,
    db: Session = Depends(get_db),
) -> list[TestFailureAnalysis]:
    """Return structured failure analyses for a persisted ExecutionReport."""
    try:
        return get_execution_report_by_id(db, report_id).output.failure_analyses
    except ExecutionReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/execution-reports/{report_id}/recommendations",
    response_model=list[ExecutionRecommendation],
    status_code=status.HTTP_200_OK,
    summary="Get actionable recommendations for an execution report",
    responses={404: {"description": "Execution report not found."}},
)
def get_execution_report_recommendations_endpoint(
    report_id: int,
    db: Session = Depends(get_db),
) -> list[ExecutionRecommendation]:
    """Return actionable recommendations for a persisted ExecutionReport."""
    try:
        return get_execution_report_by_id(db, report_id).output.recommendations
    except ExecutionReportNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
