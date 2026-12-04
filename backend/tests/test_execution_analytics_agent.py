"""Unit tests for ExecutionAnalyticsAgent registration, LLM validation, and fallback."""

from __future__ import annotations

import asyncio

from app.agents.context import AnalysisContext
from app.agents.execution_analytics_agent import ExecutionAnalyticsAgent
from app.agents.registry import default_agent_registry
from app.agents.schemas import AgentStatus, AgentTaskInput
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidAnalyticsLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI analytics summary.", '
                '"additional_recommendations": ["Monitor t1 stability."], '
                '"referenced_test_ids": ["t1"], '
                '"referenced_pattern_ids": []}'
            ),
            model="test-analytics-llm",
            provider="custom",
        )


def test_execution_analytics_agent_and_fallback() -> None:
    reg = default_agent_registry.get("execution_analytics")
    assert reg.agent_name == "execution_analytics"
    assert reg.agent_version == "1.0.0"

    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        execution_metadata={
            "test_executions": [
                {"id": 1, "analysis_id": 1, "execution_status": "completed", "started_at": "2026-12-01T00:00:00+00:00"},
                {"id": 2, "analysis_id": 1, "execution_status": "completed", "started_at": "2026-12-02T00:00:00+00:00"},
            ],
            "test_results_by_execution": {
                "1": [{"test_name": "t1", "status": "passed", "duration": 1.0}],
                "2": [{"test_name": "t1", "status": "failed", "duration": 1.5, "error_message": "AssertionError"}],
            },
        },
    )
    task = AgentTaskInput(task_type="execution_analytics")

    ai_agent = ExecutionAnalyticsAgent(llm_provider=_ValidAnalyticsLLM())
    res_ai = asyncio.run(ai_agent.execute(ctx, task))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["analytics_mode"] == "ai_assisted"
    assert res_ai.structured_output["summary"]["pass_rate"] == 50.0

    det_agent = ExecutionAnalyticsAgent(llm_provider=MockLLMProvider(model="mock"))
    res_det = asyncio.run(det_agent.execute(ctx, task))
    assert res_det.status == AgentStatus.SUCCESS
    assert res_det.structured_output["analytics_mode"] == "deterministic_fallback"
    assert res_det.warnings
