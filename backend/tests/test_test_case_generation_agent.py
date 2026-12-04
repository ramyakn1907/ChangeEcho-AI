"""Unit tests for TestCaseGenerationAgent registration, execution, and timeout fallback."""

import asyncio

from app.agents.context import AnalysisContext
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentExecutionConfig, AgentStatus, AgentTaskInput
from app.agents.test_case_generation_agent import TestCaseGenerationAgent
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidTCLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI test case summary.", '
                '"additional_notes": ["Verify order.place."], '
                '"referenced_files": ["pay.py"], "referenced_symbols": ["charge"], '
                '"referenced_recommendation_ids": ["rec_1"], "referenced_finding_ids": [], "referenced_risk_ids": []}'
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
        analysis_id=9,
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
        execution_metadata={
            "latest_test_strategy_output": {
                "recommendations": [
                    {
                        "recommendation_id": "rec_1",
                        "title": "Unit tests for charge",
                        "description": "Test charge.",
                        "test_type": "UNIT",
                        "priority": "HIGH",
                        "affected_files": ["pay.py"],
                        "affected_symbols": ["charge"],
                        "related_impact_finding_ids": [],
                        "related_risk_item_ids": [],
                        "evidence_references": ["changed_symbol:2"],
                        "expected_validation_outcome": "Passes.",
                        "human_review_required": False,
                    }
                ]
            }
        },
    )


def test_agent_registration_and_mock_execution() -> None:
    reg = AgentRegistry()
    agent = TestCaseGenerationAgent(llm_provider=MockLLMProvider("mock-model"))
    reg.register(agent)
    assert reg.get("test_case_generation") is agent
    assert "regression_test_case_generation" in agent.supported_task_types
    assert "api_test_case_generation" in agent.supported_task_types
    assert "integration_test_case_generation" in agent.supported_task_types

    res = asyncio.run(agent.execute(_ctx(), AgentTaskInput(task_type="test_case_generation")))
    assert res.status == AgentStatus.SUCCESS
    assert res.structured_output["generation_mode"] == "deterministic_fallback"
    assert res.model_used == "mock-model"


def test_agent_ai_mode_timeout_fallback_and_invalid_input() -> None:
    ai_agent = TestCaseGenerationAgent(llm_provider=_ValidTCLLM())
    res_ai = asyncio.run(ai_agent.execute(_ctx(), AgentTaskInput(task_type="api_test_case_generation")))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["generation_mode"] == "ai_assisted"

    slow_agent = TestCaseGenerationAgent(llm_provider=_SlowLLM())
    res_to = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(task_type="integration_test_case_generation"),
            config=AgentExecutionConfig(timeout_seconds=0.05),
        )
    )
    assert res_to.status == AgentStatus.SUCCESS
    assert res_to.structured_output["generation_mode"] == "deterministic_fallback"
    assert any("fallback" in w.lower() for w in res_to.warnings)

    bad_res = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(task_type="test_case_generation", parameters={"max_test_cases": 0}),
        )
    )
    assert bad_res.status == AgentStatus.FAILED
