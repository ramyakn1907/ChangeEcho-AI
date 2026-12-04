"""Unit tests for AgentOrchestrator sequential, parallel, timeout, concurrency, and failure policies."""

import asyncio

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.orchestrator import AgentOrchestrator
from app.agents.registry import AgentRegistry
from app.agents.schemas import (
    AgentExecutionRequest,
    AgentResult,
    AgentStatus,
    AgentTaskInput,
    ExecutionPolicy,
)


class FastAgent(BaseAgent):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.agent_name = name
        self.agent_description = name
        self.agent_version = "0.1.0"
        self.supported_task_types = ("run",)

    async def execute(self, context, task_input, config=None) -> AgentResult:
        await asyncio.sleep(0.02)
        return AgentResult(
            agent_name=self.agent_name,
            status=AgentStatus.SUCCESS,
            summary=f"{self.agent_name} ok",
            confidence_score=90.0,
        )


class FailingAgent(BaseAgent):
    agent_name = "failing"
    agent_description = "Fails"
    agent_version = "0.1.0"
    supported_task_types = ("run",)

    async def execute(self, context, task_input, config=None) -> AgentResult:
        raise RuntimeError("boom")


class SlowAgent(BaseAgent):
    agent_name = "slow"
    agent_description = "Sleeps"
    agent_version = "0.1.0"
    supported_task_types = ("run",)

    async def execute(self, context, task_input, config=None) -> AgentResult:
        await asyncio.sleep(2.0)
        return AgentResult(agent_name=self.agent_name, status=AgentStatus.SUCCESS)


def test_sequential_stop_on_failure_and_continue_on_failure() -> None:
    reg = AgentRegistry()
    reg.register(FastAgent("a1"))
    reg.register(FailingAgent())
    reg.register(FastAgent("a2"))
    orch = AgentOrchestrator(reg)

    reqs = [
        AgentExecutionRequest(agent_name="a1", task_input=AgentTaskInput(task_type="run")),
        AgentExecutionRequest(agent_name="failing", task_input=AgentTaskInput(task_type="run")),
        AgentExecutionRequest(agent_name="a2", task_input=AgentTaskInput(task_type="run")),
    ]

    # Stop on failure
    ctx1 = AnalysisContext(analysis_id=1, repository_id=1)
    summary1 = asyncio.run(
        orch.run(ctx1, reqs, ExecutionPolicy(sequential=True, stop_on_failure=True))
    )
    assert summary1.overall_status == AgentStatus.PARTIAL
    assert summary1.succeeded == 1
    assert summary1.failed == 1
    assert summary1.skipped == 1

    # Continue on failure
    ctx2 = AnalysisContext(analysis_id=1, repository_id=1)
    summary2 = asyncio.run(
        orch.run(ctx2, reqs, ExecutionPolicy(sequential=True, stop_on_failure=False))
    )
    assert summary2.overall_status == AgentStatus.PARTIAL
    assert summary2.succeeded == 2
    assert summary2.failed == 1
    assert summary2.skipped == 0


def test_parallel_execution_and_max_concurrency() -> None:
    active = 0
    max_seen = 0

    class TrackedAgent(BaseAgent):
        def __init__(self, name: str) -> None:
            super().__init__()
            self.agent_name = name
            self.agent_description = name
            self.agent_version = "0.1.0"
            self.supported_task_types = ("run",)

        async def execute(self, context, task_input, config=None) -> AgentResult:
            nonlocal active, max_seen
            active += 1
            max_seen = max(max_seen, active)
            await asyncio.sleep(0.05)
            active -= 1
            return AgentResult(agent_name=self.agent_name, status=AgentStatus.SUCCESS)

    reg = AgentRegistry()
    reqs = []
    for i in range(4):
        name = f"p{i}"
        reg.register(TrackedAgent(name))
        reqs.append(AgentExecutionRequest(agent_name=name, task_input=AgentTaskInput(task_type="run")))

    orch = AgentOrchestrator(reg)
    ctx = AnalysisContext(analysis_id=1, repository_id=1)
    summary = asyncio.run(
        orch.run(ctx, reqs, ExecutionPolicy(sequential=False, max_concurrency=2))
    )
    assert summary.overall_status == AgentStatus.SUCCESS
    assert summary.succeeded == 4
    assert max_seen <= 2


def test_execution_timeout() -> None:
    reg = AgentRegistry()
    reg.register(SlowAgent())
    orch = AgentOrchestrator(reg)
    ctx = AnalysisContext(analysis_id=1, repository_id=1)
    summary = asyncio.run(
        orch.run(
            ctx,
            [AgentExecutionRequest(agent_name="slow", task_input=AgentTaskInput(task_type="run"))],
            ExecutionPolicy(timeout_seconds=0.05),
        )
    )
    assert summary.overall_status == AgentStatus.FAILED
    assert summary.failed == 1
    assert "timed out" in summary.results[0].errors[0].lower()
