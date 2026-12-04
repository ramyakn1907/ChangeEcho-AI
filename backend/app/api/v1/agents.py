"""Agent discovery and execution API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.agents.exceptions import AgentNotFoundError, UnsupportedTaskTypeError
from app.agents.registry import default_agent_registry
from app.agents.schemas import (
    AgentExecutionRecordResponse,
    AgentInfoResponse,
    ExecuteAgentsRequest,
    OrchestratedExecutionSummary,
)
from app.db.session import get_db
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
