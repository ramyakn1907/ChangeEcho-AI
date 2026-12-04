"""Agent discovery and execution API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.exceptions import AgentNotFoundError, UnsupportedTaskTypeError
from app.agents.registry import default_agent_registry
from app.agents.schemas import (
    AgentExecutionRecordResponse,
    AgentInfoResponse,
    AgentStatus,
    ExecuteAgentsRequest,
    OrchestratedExecutionSummary,
)
from app.db.models import AgentExecution, Analysis, ImpactLevel
from app.db.session import get_db
from app.schemas.change_understanding import (
    ChangeUnderstandingOutput,
    ChangeUnderstandingRetrievalResponse,
)
from app.schemas.dependency_impact import (
    DependencyImpactOutput,
    DependencyImpactRetrievalResponse,
)
from app.schemas.risk_assessment import (
    RiskAssessmentOutput,
    RiskAssessmentRetrievalResponse,
    RiskCategory,
    RiskConfidence,
)
from app.schemas.test_case_generation import (
    GeneratedTestCasesRetrievalResponse,
    TestCaseCategory,
    TestCaseGenerationOutput,
)
from app.schemas.test_code_generation import (
    GeneratedTestCode,
    GeneratedTestCodeRetrievalResponse,
    TestCodeGenerationOutput,
    TestCodeStatus,
    TestFramework,
    TestLanguage,
)
from app.schemas.test_strategy import (
    CoverageGapStatus,
    TestPriority,
    TestStrategyOutput,
    TestStrategyRetrievalResponse,
    TestType,
)
from app.services.agent_execution_service import (
    AnalysisNotFoundForAgentError,
    ConcurrentAgentExecutionError,
    execute_agents_for_analysis,
    list_agent_executions,
)

router = APIRouter()


@router.get(
    "/agents",
    response_model=list[AgentInfoResponse],
    status_code=status.HTTP_200_OK,
    summary="List available agents",
)
def list_available_agents_endpoint() -> list[AgentInfoResponse]:
    """Return metadata for all registered ChangeEcho AI agents."""
    return default_agent_registry.list_agents()


@router.get(
    "/agents/{agent_name}",
    response_model=AgentInfoResponse,
    status_code=status.HTTP_200_OK,
    summary="Get agent details",
)
def get_agent_details_endpoint(agent_name: str) -> AgentInfoResponse:
    """Return metadata for a specific registered agent."""
    try:
        agent = default_agent_registry.get(agent_name)
    except AgentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return AgentInfoResponse(
        agent_name=agent.agent_name,
        agent_description=agent.agent_description,
        agent_version=agent.agent_version,
        supported_task_types=list(agent.supported_task_types),
    )


@router.get(
    "/analyses/{analysis_id}/agents",
    response_model=list[AgentExecutionRecordResponse],
    status_code=status.HTTP_200_OK,
    summary="Get analysis agent executions",
)
def get_analysis_agent_executions_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> list[AgentExecutionRecordResponse]:
    """Return persisted agent execution records for a given analysis."""
    try:
        rows = list_agent_executions(db, analysis_id)
    except AnalysisNotFoundForAgentError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        AgentExecutionRecordResponse(
            id=r.id,
            analysis_id=r.analysis_id,
            agent_name=r.agent_name,
            agent_version=r.agent_version,
            execution_status=r.execution_status,
            input_metadata=dict(r.input_metadata or {}),
            structured_output=dict(r.structured_output or {}),
            confidence_score=r.confidence_score,
            warnings=list(r.warnings or []),
            errors=list(r.errors or []),
            model_used=r.model_used,
            token_usage=r.token_usage,
            execution_duration=r.execution_duration,
            started_at=r.started_at,
            completed_at=r.completed_at,
        )
        for r in rows
    ]


@router.post(
    "/analyses/{analysis_id}/agents/execute",
    response_model=OrchestratedExecutionSummary,
    status_code=status.HTTP_200_OK,
    summary="Execute selected agents for an analysis",
    responses={
        404: {"description": "Analysis or requested agent not found."},
        409: {"description": "Concurrent agent execution conflict."},
        422: {"description": "Unsupported task_type or invalid request."},
    },
)
async def execute_agents_endpoint(
    analysis_id: int,
    payload: ExecuteAgentsRequest,
    db: Session = Depends(get_db),
) -> OrchestratedExecutionSummary:
    """Execute one or more registered agents against an analysis and persist results."""
    try:
        return await execute_agents_for_analysis(
            db=db,
            analysis_id=analysis_id,
            requests=payload.requests,
            policy=payload.policy,
        )
    except AnalysisNotFoundForAgentError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AgentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except UnsupportedTaskTypeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ConcurrentAgentExecutionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/analyses/{analysis_id}/change-understanding",
    response_model=ChangeUnderstandingRetrievalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest Change Understanding Agent result",
    responses={
        404: {"description": "Analysis not found or no successful Change Understanding result exists."},
    },
)
def get_change_understanding_endpoint(
    analysis_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ChangeUnderstandingRetrievalResponse:
    """Return the latest successful Change Understanding Agent output with pagination."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "change_understanding",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful change_understanding result found for analysis {analysis_id}.",
        )

    full_output = ChangeUnderstandingOutput.model_validate(latest.structured_output)
    total_files = len(full_output.file_explanations)
    total_symbols = len(full_output.symbol_explanations)

    paged_output = full_output.model_copy(
        update={
            "file_explanations": full_output.file_explanations[offset : offset + limit],
            "symbol_explanations": full_output.symbol_explanations[offset : offset + limit],
        }
    )

    return ChangeUnderstandingRetrievalResponse(
        analysis_id=analysis_id,
        agent_name=latest.agent_name,
        agent_version=latest.agent_version,
        execution_status=latest.execution_status,
        model_used=latest.model_used,
        confidence_score=latest.confidence_score,
        total_file_explanations=total_files,
        total_symbol_explanations=total_symbols,
        output=paged_output,
    )


@router.get(
    "/analyses/{analysis_id}/dependency-impact",
    response_model=DependencyImpactRetrievalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest Dependency & Impact Reasoning Agent result",
    responses={
        404: {"description": "Analysis not found or no successful Dependency Impact result exists."},
    },
)
def get_dependency_impact_endpoint(
    analysis_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DependencyImpactRetrievalResponse:
    """Return the latest successful Dependency & Impact Reasoning Agent output with pagination."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "dependency_impact",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful dependency_impact result found for analysis {analysis_id}.",
        )

    full_output = DependencyImpactOutput.model_validate(latest.structured_output)
    total_direct = len(full_output.direct_dependents)
    total_transitive = len(full_output.transitive_dependents)
    total_paths = len(full_output.dependency_paths)

    paged_output = full_output.model_copy(
        update={
            "direct_dependents": full_output.direct_dependents[offset : offset + limit],
            "transitive_dependents": full_output.transitive_dependents[offset : offset + limit],
            "dependency_paths": full_output.dependency_paths[offset : offset + limit],
        }
    )

    return DependencyImpactRetrievalResponse(
        analysis_id=analysis_id,
        agent_name=latest.agent_name,
        agent_version=latest.agent_version,
        execution_status=latest.execution_status,
        model_used=latest.model_used,
        confidence_score=latest.confidence_score,
        total_direct_dependents=total_direct,
        total_transitive_dependents=total_transitive,
        total_dependency_paths=total_paths,
        output=paged_output,
    )


@router.get(
    "/analyses/{analysis_id}/risk-assessment",
    response_model=RiskAssessmentRetrievalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest Risk Assessment Agent result",
    responses={
        404: {"description": "Analysis not found or no successful Risk Assessment result exists."},
    },
)
def get_risk_assessment_endpoint(
    analysis_id: int,
    severity: ImpactLevel | None = Query(default=None, description="Filter by risk severity."),
    risk_category: RiskCategory | None = Query(default=None, description="Filter by risk category."),
    confidence: RiskConfidence | None = Query(default=None, description="Filter by confidence tier."),
    human_review_required: bool | None = Query(
        default=None, description="Filter by whether human review is required."
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RiskAssessmentRetrievalResponse:
    """Return the latest successful Risk Assessment Agent output with filtering and pagination."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "risk_assessment",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful risk_assessment result found for analysis {analysis_id}.",
        )

    full_output = RiskAssessmentOutput.model_validate(latest.structured_output)
    total_items = len(full_output.risk_items)

    filtered = full_output.risk_items
    if severity is not None:
        filtered = [item for item in filtered if item.severity == severity]
    if risk_category is not None:
        filtered = [item for item in filtered if item.risk_category == risk_category]
    if confidence is not None:
        filtered = [item for item in filtered if item.confidence == confidence]
    if human_review_required is not None:
        filtered = [item for item in filtered if item.human_review_required == human_review_required]

    paged_output = full_output.model_copy(
        update={"risk_items": filtered[offset : offset + limit]}
    )

    return RiskAssessmentRetrievalResponse(
        analysis_id=analysis_id,
        agent_name=latest.agent_name,
        agent_version=latest.agent_version,
        execution_status=latest.execution_status,
        model_used=latest.model_used,
        confidence_score=latest.confidence_score,
        total_risk_items=total_items,
        filtered_risk_items=len(filtered),
        output=paged_output,
    )


@router.get(
    "/analyses/{analysis_id}/test-strategy",
    response_model=TestStrategyRetrievalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest Test Strategy Agent result",
    responses={
        404: {"description": "Analysis not found or no successful Test Strategy result exists."},
    },
)
def get_test_strategy_endpoint(
    analysis_id: int,
    priority: TestPriority | None = Query(default=None, description="Filter by test priority."),
    test_type: TestType | None = Query(default=None, description="Filter by test type."),
    human_review_required: bool | None = Query(
        default=None, description="Filter by human review requirement."
    ),
    gap_status: CoverageGapStatus | None = Query(
        default=None, description="Filter coverage gaps by status."
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> TestStrategyRetrievalResponse:
    """Return the latest successful Test Strategy Agent output with filtering and pagination."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "test_strategy",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful test_strategy result found for analysis {analysis_id}.",
        )

    full_output = TestStrategyOutput.model_validate(latest.structured_output)
    total_recs = len(full_output.recommendations)

    filtered_recs = full_output.recommendations
    if priority is not None:
        filtered_recs = [r for r in filtered_recs if r.priority == priority]
    if test_type is not None:
        filtered_recs = [r for r in filtered_recs if r.test_type == test_type]
    if human_review_required is not None:
        filtered_recs = [r for r in filtered_recs if r.human_review_required == human_review_required]

    filtered_gaps = full_output.coverage_gaps
    if gap_status is not None:
        filtered_gaps = [g for g in filtered_gaps if g.gap_status == gap_status]

    return TestStrategyRetrievalResponse(
        analysis_id=analysis_id,
        agent_name=latest.agent_name,
        agent_version=latest.agent_version,
        execution_status=latest.execution_status,
        model_used=latest.model_used,
        confidence_score=latest.confidence_score,
        analysis_mode=full_output.analysis_mode,
        strategy_summary=full_output.strategy_summary,
        total_recommendations=total_recs,
        filtered_recommendations=len(filtered_recs),
        recommendations=filtered_recs[offset : offset + limit],
        coverage_gaps=filtered_gaps,
    )


@router.get(
    "/analyses/{analysis_id}/generated-test-cases",
    response_model=GeneratedTestCasesRetrievalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest generated test cases for an analysis",
    responses={
        404: {"description": "Analysis not found or no successful Test Case Generation result exists."},
    },
)
def get_generated_test_cases_endpoint(
    analysis_id: int,
    test_category: TestCaseCategory | None = Query(default=None, description="Filter by test category."),
    priority: TestPriority | None = Query(default=None, description="Filter by test priority."),
    human_review_required: bool | None = Query(
        default=None, description="Filter by human review requirement."
    ),
    generation_mode: str | None = Query(
        default=None, description="Filter by generation mode (ai_assisted or deterministic_fallback)."
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> GeneratedTestCasesRetrievalResponse:
    """Return the latest successful Test Case Generation Agent output with filtering and pagination."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "test_case_generation",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful test_case_generation result found for analysis {analysis_id}.",
        )

    full_output = TestCaseGenerationOutput.model_validate(latest.structured_output)
    total_cases = len(full_output.test_cases)

    filtered = full_output.test_cases
    if test_category is not None:
        filtered = [tc for tc in filtered if tc.test_category == test_category]
    if priority is not None:
        filtered = [tc for tc in filtered if tc.priority == priority]
    if human_review_required is not None:
        filtered = [tc for tc in filtered if tc.human_review_required == human_review_required]
    if generation_mode is not None:
        filtered = [tc for tc in filtered if tc.generation_mode == generation_mode]

    return GeneratedTestCasesRetrievalResponse(
        analysis_id=analysis_id,
        agent_name=latest.agent_name,
        agent_version=latest.agent_version,
        execution_status=latest.execution_status,
        model_used=latest.model_used,
        confidence_score=latest.confidence_score,
        generation_mode=full_output.generation_mode,
        summary=full_output.summary,
        total_test_cases=total_cases,
        filtered_test_cases=len(filtered),
        test_cases=filtered[offset : offset + limit],
    )


@router.get(
    "/analyses/{analysis_id}/generated-test-code",
    response_model=GeneratedTestCodeRetrievalResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest generated test code artifacts for an analysis",
    responses={
        404: {"description": "Analysis not found or no successful Test Code Generation result exists."},
    },
)
def get_generated_test_code_endpoint(
    analysis_id: int,
    language: TestLanguage | None = Query(default=None, description="Filter by target language."),
    framework: TestFramework | None = Query(default=None, description="Filter by test framework."),
    validation_status: TestCodeStatus | None = Query(
        default=None, description="Filter by AST/static validation status."
    ),
    generation_mode: str | None = Query(
        default=None, description="Filter by generation mode (ai_assisted or deterministic)."
    ),
    human_review_required: bool | None = Query(
        default=None, description="Filter by human review requirement."
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> GeneratedTestCodeRetrievalResponse:
    """Return the latest successful Test Code Generation Agent output with filtering and pagination."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "test_code_generation",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful test_code_generation result found for analysis {analysis_id}.",
        )

    full_output = TestCodeGenerationOutput.model_validate(latest.structured_output)
    total_artifacts = len(full_output.artifacts)

    filtered = full_output.artifacts
    if language is not None:
        filtered = [a for a in filtered if a.language == language]
    if framework is not None:
        filtered = [a for a in filtered if a.framework == framework]
    if validation_status is not None:
        filtered = [a for a in filtered if a.status == validation_status]
    if generation_mode is not None:
        filtered = [a for a in filtered if a.generation_mode == generation_mode]
    if human_review_required is not None:
        filtered = [a for a in filtered if a.human_review_required == human_review_required]

    return GeneratedTestCodeRetrievalResponse(
        analysis_id=analysis_id,
        agent_name=latest.agent_name,
        agent_version=latest.agent_version,
        execution_status=latest.execution_status,
        model_used=latest.model_used,
        confidence_score=latest.confidence_score,
        generation_mode=full_output.generation_mode,
        summary=full_output.summary,
        total_artifacts=total_artifacts,
        filtered_artifacts=len(filtered),
        artifacts=filtered[offset : offset + limit],
    )


@router.get(
    "/analyses/{analysis_id}/generated-test-code/{code_id}",
    response_model=GeneratedTestCode,
    status_code=status.HTTP_200_OK,
    summary="Get a single generated test code artifact by ID",
    responses={
        404: {"description": "Analysis, generation result, or artifact ID not found."},
    },
)
def get_generated_test_code_by_id_endpoint(
    analysis_id: int,
    code_id: str,
    db: Session = Depends(get_db),
) -> GeneratedTestCode:
    """Return a single generated test code artifact for an analysis."""
    if db.get(Analysis, analysis_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )

    latest = db.execute(
        select(AgentExecution)
        .where(
            AgentExecution.analysis_id == analysis_id,
            AgentExecution.agent_name == "test_code_generation",
            AgentExecution.execution_status == AgentStatus.SUCCESS.value,
        )
        .order_by(AgentExecution.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if latest is None or not latest.structured_output:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No successful test_code_generation result found for analysis {analysis_id}.",
        )

    full_output = TestCodeGenerationOutput.model_validate(latest.structured_output)
    for artifact in full_output.artifacts:
        if artifact.generated_code_id == code_id:
            return artifact

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Generated test code artifact '{code_id}' was not found for analysis {analysis_id}.",
    )
