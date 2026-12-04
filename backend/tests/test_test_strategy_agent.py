"""Unit tests for TestStrategyAgent registration, execution, and timeout fallback."""

import asyncio

from app.agents.context import AnalysisContext
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentExecutionConfig, AgentStatus, AgentTaskInput
from app.agents.test_strategy_agent import TestStrategyAgent
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidTestStrategyLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI prioritized test strategy.", '
                '"additional_notes": ["Run order.py regression tests."], '
                '"referenced_files": ["order.py"], "referenced_finding_ids": [1]}'
            ),
            model="test-llm",
            provider="custom",
        )


class _SlowLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        await asyncio.sleep(2.0)
        return LLMResponse(content="{}", model="slow", provider="custom")


def _ctx() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=4,
        repository_id=1,
        changed_files=[{"id": 1, "file_path": "pay.py", "change_type": "modified"}],
        changed_symbols=[
            {
                "id": 2,
                "file_path": "pay.py",
                "symbol_name": "charge",
                "qualified_name": "charge",
                "symbol_type": "function",
                "symbol_change_type": "modified",
                "signature_changed": True,
            }
        ],
        impact_findings=[
            {
                "id": 1,
                "affected_component": "order.place",
                "affected_file_path": "order.py",
                "impact_score": 78.0,
                "impact_type": "direct",
                "dependency_distance": 1,
                "evidence_confidence_score": 88.0,
                "impact_path": {"path_nodes": ["pay.charge", "order.place"], "relationship_types": ["CALLS"]},
            }
        ],
    )


def test_agent_registration_and_mock_execution() -> None:
    reg = AgentRegistry()
    agent = TestStrategyAgent(llm_provider=MockLLMProvider("mock-model"))
    reg.register(agent)
    assert reg.get("test_strategy") is agent
    assert "regression_test_planning" in agent.supported_task_types
    assert "test_coverage_analysis" in agent.supported_task_types

    res = asyncio.run(agent.execute(_ctx(), AgentTaskInput(task_type="test_strategy")))
    assert res.status == AgentStatus.SUCCESS
    assert res.structured_output["analysis_mode"] == "deterministic_fallback"
    assert res.model_used == "mock-model"


def test_agent_ai_mode_timeout_fallback_and_invalid_input() -> None:
    ai_agent = TestStrategyAgent(llm_provider=_ValidTestStrategyLLM())
    res_ai = asyncio.run(ai_agent.execute(_ctx(), AgentTaskInput(task_type="regression_test_planning")))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["analysis_mode"] == "ai_assisted"

    slow_agent = TestStrategyAgent(llm_provider=_SlowLLM())
    res_to = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(task_type="test_coverage_analysis"),
            config=AgentExecutionConfig(timeout_seconds=0.05),
        )
    )
    assert res_to.status == AgentStatus.SUCCESS
    assert res_to.structured_output["analysis_mode"] == "deterministic_fallback"
    assert any("fallback" in w.lower() for w in res_to.warnings)

    bad_res = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(task_type="test_strategy", parameters={"max_recommendations": 0}),
        )
    )
    assert bad_res.status == AgentStatus.FAILED
