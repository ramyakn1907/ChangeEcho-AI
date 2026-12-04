"""API endpoints for Advanced Test Discovery & Coverage Gap Detection."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.schemas import AgentExecutionRequest, AgentStatus, AgentTaskInput
from app.db.models import Analysis
from app.db.session import get_db
from app.schemas.test_discovery import (
    CoverageGapCategory,
    DiscoveredTest,
    DiscoveryMethod,
    TestCoverageGap,
    TestCoverageMapping,
    TestDiscoveryResponse,
    TestDiscoverySummary,
)
from app.services.agent_execution_service import execute_agents_for_analysis
from app.services.test_discovery_orchestration_service import (
    TestDiscoveryNotFoundError,
    get_latest_test_discovery_report,
)

router = APIRouter()


class DiscoveredTestsListResponse(BaseModel):
    analysis_id: int
    total: int
    filtered: int
    items: list[DiscoveredTest]


class TestMappingsListResponse(BaseModel):
    analysis_id: int
    total: int
    items: list[TestCoverageMapping]


class CoverageGapsListResponse(BaseModel):
    analysis_id: int
    total: int
    filtered: int
    items: list[TestCoverageGap]


def _ensure_analysis_exists(db: Session, analysis_id: int) -> Analysis:
    row = db.get(Analysis, analysis_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return row


@router.post(
    "/analyses/{analysis_id}/discover-tests",
    response_model=TestDiscoveryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Discover existing repository tests and detect coverage gaps",
    responses={404: {"description": "Analysis not found."}},
)
async def discover_tests_endpoint(
    analysis_id: int,
    workspace_path: str | None = Query(default=None, description="Optional override workspace path."),
    db: Session = Depends(get_db),
) -> TestDiscoveryResponse:
    """Run TestDiscoveryAgent for an analysis and persist structured discovery results."""
    _ensure_analysis_exists(db, analysis_id)
    params: dict = {"analysis_id": analysis_id}
    if workspace_path is not None:
        params["workspace_path"] = workspace_path

    summary = await execute_agents_for_analysis(
        db=db,
        analysis_id=analysis_id,
        requests=[
            AgentExecutionRequest(
                agent_name="test_discovery",
                task_input=AgentTaskInput(
                    task_type="test_discovery",
                    parameters=params,
                ),
            )
        ],
    )
    if not summary.results or summary.results[0].status != AgentStatus.SUCCESS:
        err = summary.results[0].errors if summary.results else ["Unknown agent error"]
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Test discovery failed: {err}",
        )
    return get_latest_test_discovery_report(db, analysis_id)


@router.get(
    "/analyses/{analysis_id}/discovered-tests",
    response_model=DiscoveredTestsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve discovered tests with filters and pagination",
    responses={404: {"description": "Analysis or discovery report not found."}},
)
def get_discovered_tests_endpoint(
    analysis_id: int,
    framework: str | None = Query(default=None),
    language: str | None = Query(default=None),
    discovery_method: DiscoveryMethod | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DiscoveredTestsListResponse:
    """Return discovered tests for analysis_id with optional filtering and pagination."""
    _ensure_analysis_exists(db, analysis_id)
    try:
        report = get_latest_test_discovery_report(db, analysis_id)
    except TestDiscoveryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    items = report.output.discovered_tests
    total = len(items)
    if framework is not None:
        items = [t for t in items if t.framework.lower() == framework.lower()]
    if language is not None:
        items = [t for t in items if t.language.lower() == language.lower()]
    if discovery_method is not None:
        items = [t for t in items if t.discovery_method == discovery_method]

    return DiscoveredTestsListResponse(
        analysis_id=analysis_id,
        total=total,
        filtered=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/analyses/{analysis_id}/test-mappings",
    response_model=TestMappingsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve test-to-source mappings",
    responses={404: {"description": "Analysis or discovery report not found."}},
)
def get_test_mappings_endpoint(
    analysis_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TestMappingsListResponse:
    """Return paginated test-to-source mappings for analysis_id."""
    _ensure_analysis_exists(db, analysis_id)
    try:
        report = get_latest_test_discovery_report(db, analysis_id)
    except TestDiscoveryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    items = report.output.mappings
    return TestMappingsListResponse(
        analysis_id=analysis_id,
        total=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/analyses/{analysis_id}/coverage-gaps",
    response_model=CoverageGapsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve detected coverage gaps with category and priority filters",
    responses={404: {"description": "Analysis or discovery report not found."}},
)
def get_coverage_gaps_endpoint(
    analysis_id: int,
    category: CoverageGapCategory | None = Query(default=None),
    priority: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CoverageGapsListResponse:
    """Return detected coverage gaps for analysis_id."""
    _ensure_analysis_exists(db, analysis_id)
    try:
        report = get_latest_test_discovery_report(db, analysis_id)
    except TestDiscoveryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    items = report.output.coverage_gaps
    total = len(items)
    if category is not None:
        items = [g for g in items if g.category == category]
    if priority is not None:
        items = [g for g in items if g.priority.upper() == priority.upper()]

    return CoverageGapsListResponse(
        analysis_id=analysis_id,
        total=total,
        filtered=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/analyses/{analysis_id}/test-discovery-summary",
    response_model=TestDiscoverySummary,
    status_code=status.HTTP_200_OK,
    summary="Retrieve dashboard-ready test discovery and coverage summary",
    responses={404: {"description": "Analysis or discovery report not found."}},
)
def get_test_discovery_summary_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> TestDiscoverySummary:
    """Return frontend-ready discovery & coverage summary for analysis_id."""
    _ensure_analysis_exists(db, analysis_id)
    try:
        return get_latest_test_discovery_report(db, analysis_id).summary
    except TestDiscoveryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
