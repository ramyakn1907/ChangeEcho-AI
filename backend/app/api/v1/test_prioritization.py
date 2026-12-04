"""API endpoints for Test Prioritization & Intelligent Regression Selection."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.schemas import AgentExecutionRequest, AgentStatus, AgentTaskInput
from app.db.models import Analysis
from app.db.session import get_db
from app.schemas.test_prioritization import (
    ExcludedTest,
    PrioritizedTest,
    PriorityCategory,
    RegressionPlanListResponse,
    SelectionMode,
    TestPriorityResponse,
    TestSelectionConstraints,
)
from app.services.agent_execution_service import execute_agents_for_analysis
from app.services.test_prioritization_orchestration_service import (
    RegressionPlanNotFoundError,
    get_latest_regression_plan,
    get_regression_plan_by_id,
    list_regression_plans,
)

router = APIRouter()


class PrioritizeTestsRequestBody(BaseModel):
    selection_mode: SelectionMode = SelectionMode.IMPACT_BASED
    constraints: TestSelectionConstraints = Field(default_factory=TestSelectionConstraints)


class PrioritizedTestsListResponse(BaseModel):
    analysis_id: int
    total: int
    filtered: int
    items: list[PrioritizedTest]


class SelectedTestsListResponse(BaseModel):
    plan_id: int
    total: int
    items: list[PrioritizedTest]


class ExcludedTestsListResponse(BaseModel):
    plan_id: int
    total: int
    items: list[ExcludedTest]


def _ensure_analysis(db: Session, analysis_id: int) -> Analysis:
    row = db.get(Analysis, analysis_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return row


@router.post(
    "/analyses/{analysis_id}/prioritize-tests",
    response_model=TestPriorityResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Prioritize candidate tests and create a regression plan",
    responses={404: {"description": "Analysis not found."}},
)
async def prioritize_tests_endpoint(
    analysis_id: int,
    payload: Optional[PrioritizeTestsRequestBody] = Body(default=None),
    db: Session = Depends(get_db),
) -> TestPriorityResponse:
    """Run TestPrioritizationAgent for an analysis and persist a RegressionPlan."""
    _ensure_analysis(db, analysis_id)
    req_body = payload or PrioritizeTestsRequestBody()

    summary = await execute_agents_for_analysis(
        db=db,
        analysis_id=analysis_id,
        requests=[
            AgentExecutionRequest(
                agent_name="test_prioritization",
                task_input=AgentTaskInput(
                    task_type="test_prioritization",
                    parameters={
                        "analysis_id": analysis_id,
                        "selection_mode": req_body.selection_mode.value,
                        "constraints": req_body.constraints.model_dump(mode="json"),
                    },
                ),
            )
        ],
    )
    if not summary.results or summary.results[0].status != AgentStatus.SUCCESS:
        err = summary.results[0].errors if summary.results else ["Unknown agent failure"]
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Test prioritization failed: {err}",
        )
    return get_latest_regression_plan(db, analysis_id)


@router.get(
    "/analyses/{analysis_id}/prioritized-tests",
    response_model=PrioritizedTestsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve prioritized tests with category and framework filters",
    responses={404: {"description": "Analysis or regression plan not found."}},
)
def get_prioritized_tests_endpoint(
    analysis_id: int,
    category: PriorityCategory | None = Query(default=None),
    framework: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PrioritizedTestsListResponse:
    """Return latest prioritized tests for analysis_id with filtering and pagination."""
    _ensure_analysis(db, analysis_id)
    try:
        latest = get_latest_regression_plan(db, analysis_id)
    except RegressionPlanNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    items = latest.plan.prioritized_tests
    total = len(items)
    if category is not None:
        items = [t for t in items if t.priority_category == category]
    if framework is not None:
        items = [t for t in items if t.test_framework.lower() == framework.lower()]

    return PrioritizedTestsListResponse(
        analysis_id=analysis_id,
        total=total,
        filtered=len(items),
        items=items[offset : offset + limit],
    )


@router.get(
    "/analyses/{analysis_id}/regression-plans",
    response_model=RegressionPlanListResponse,
    status_code=status.HTTP_200_OK,
    summary="List persisted regression plans for an analysis",
    responses={404: {"description": "Analysis not found."}},
)
def list_regression_plans_endpoint(
    analysis_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RegressionPlanListResponse:
    """Return paginated regression plans for analysis_id."""
    _ensure_analysis(db, analysis_id)
    return list_regression_plans(db, analysis_id, limit=limit, offset=offset)


@router.get(
    "/regression-plans/{plan_id}",
    response_model=TestPriorityResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a complete regression plan by ID",
    responses={404: {"description": "Regression plan not found."}},
)
def get_regression_plan_endpoint(
    plan_id: int,
    db: Session = Depends(get_db),
) -> TestPriorityResponse:
    """Return complete persisted RegressionPlan."""
    try:
        return get_regression_plan_by_id(db, plan_id)
    except RegressionPlanNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/regression-plans/{plan_id}/selected-tests",
    response_model=SelectedTestsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Get selected tests for a regression plan",
    responses={404: {"description": "Regression plan not found."}},
)
def get_regression_plan_selected_endpoint(
    plan_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SelectedTestsListResponse:
    """Return paginated selected tests for plan_id."""
    try:
        plan = get_regression_plan_by_id(db, plan_id).plan
    except RegressionPlanNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return SelectedTestsListResponse(
        plan_id=plan_id,
        total=len(plan.selected_tests),
        items=plan.selected_tests[offset : offset + limit],
    )


@router.get(
    "/regression-plans/{plan_id}/excluded-tests",
    response_model=ExcludedTestsListResponse,
    status_code=status.HTTP_200_OK,
    summary="Get excluded tests and reasons for a regression plan",
    responses={404: {"description": "Regression plan not found."}},
)
def get_regression_plan_excluded_endpoint(
    plan_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ExcludedTestsListResponse:
    """Return paginated excluded tests with constraint reasons for plan_id."""
    try:
        plan = get_regression_plan_by_id(db, plan_id).plan
    except RegressionPlanNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ExcludedTestsListResponse(
        plan_id=plan_id,
        total=len(plan.excluded_tests),
        items=plan.excluded_tests[offset : offset + limit],
    )
