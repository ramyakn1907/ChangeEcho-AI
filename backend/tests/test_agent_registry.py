"""Unit tests for AgentRegistry registration, lookup, and validation."""

import pytest

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.exceptions import (
    AgentConfigurationError,
    AgentNotFoundError,
    DuplicateAgentError,
)
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput


class AlphaAgent(BaseAgent):
    agent_name = "alpha"
    agent_description = "Alpha"
    agent_version = "0.1.0"
    supported_task_types = ("impact", "summary")

    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        return AgentResult(agent_name=self.agent_name, status=AgentStatus.SUCCESS)


class InvalidAgent(BaseAgent):
    agent_name = ""
    agent_description = "Invalid"
    agent_version = "0.1.0"
    supported_task_types = ("impact",)

    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        return AgentResult(agent_name="invalid", status=AgentStatus.SUCCESS)


def test_register_lookup_filter_and_duplicate_rejection() -> None:
    reg = AgentRegistry()
    alpha = AlphaAgent()
    reg.register(alpha)

    assert reg.get("alpha") is alpha
    assert len(reg.list_agents()) == 1
    assert len(reg.filter_by_task_type("impact")) == 1
    assert len(reg.filter_by_task_type("nonexistent")) == 0

    with pytest.raises(DuplicateAgentError):
        reg.register(AlphaAgent())

    with pytest.raises(AgentNotFoundError):
        reg.get("missing")

    with pytest.raises(AgentConfigurationError):
        reg.register(InvalidAgent())
