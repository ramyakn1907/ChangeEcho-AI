"""Unit tests for BaseAgent interface, AgentResult validation, and MockLLMProvider integration."""

import asyncio

import pytest
from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.exceptions import UnsupportedTaskTypeError
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.services.llm.base import MockLLMProvider


class SampleAgent(BaseAgent):
    agent_name = "sample_agent"
    agent_description = "Sample test agent"
    agent_version = "1.0.0"
    supported_task_types = ("summarize",)

    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        self.validate_task_input(task_input)
        resp = await self.invoke_llm(f"Analysis {context.analysis_id}")
        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=resp.content,
            confidence_score=95.0,
            model_used=resp.model,
        )


def test_base_agent_with_mock_llm_provider() -> None:
    agent = SampleAgent(llm_provider=MockLLMProvider(model="mock-gpt"))
    ctx = AnalysisContext(analysis_id=1, repository_id=1)
    res = asyncio.run(agent.execute(ctx, AgentTaskInput(task_type="summarize")))
    assert res.status == AgentStatus.SUCCESS
    assert res.model_used == "mock-gpt"
    assert "[mock:mock-gpt]" in res.summary


def test_unsupported_task_type_raises() -> None:
    agent = SampleAgent(llm_provider=MockLLMProvider(model="mock-gpt"))
    ctx = AnalysisContext(analysis_id=1, repository_id=1)
    with pytest.raises(UnsupportedTaskTypeError):
        asyncio.run(agent.execute(ctx, AgentTaskInput(task_type="unknown_task")))


def test_agent_result_confidence_bounds_and_invalid_output() -> None:
    with pytest.raises(ValidationError):
        AgentResult(
            agent_name="sample",
            status=AgentStatus.SUCCESS,
            confidence_score=105.0,
        )
    with pytest.raises(ValidationError):
        AgentResult(
            agent_name="sample",
            status=AgentStatus.SUCCESS,
            confidence_score=-1.0,
        )
    with pytest.raises(ValidationError):
        AgentResult(
            agent_name="",
            status="invalid_status",  # type: ignore[arg-type]
        )
