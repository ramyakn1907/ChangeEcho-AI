"""Unit tests for TestCodeGenerationAgent registration, execution, and timeout fallback."""

from __future__ import annotations

import asyncio

from app.agents.context import AnalysisContext
from app.agents.registry import AgentRegistry, default_agent_registry
from app.agents.schemas import AgentExecutionConfig, AgentStatus, AgentTaskInput
from app.agents.test_code_generation_agent import TestCodeGenerationAgent
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidCodeLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI test code summary.", '
                '"code_overrides": {"tc_1": "import pytest\\n\\ndef test_charge_ok():\\n    assert True\\n"}, '
                '"referenced_files": ["pay.py"], '
                '"referenced_test_case_ids": ["tc_1"]}'
            ),
            model="test-code-llm",
            provider="custom",
        )


class _SlowCodeLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        await asyncio.sleep(2.0)
        return LLMResponse(content="{}", model="slow", provider="custom")


def _ctx() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=15,
        repository_id=2,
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
            "latest_test_case_generation_output": {
                "test_cases": [
                    {
                        "test_case_id": "tc_1",
                        "title": "Happy path for charge",
                        "objective": "Verify charge succeeds.",
                        "test_category": "POSITIVE",
                        "priority": "HIGH",
                        "related_files": ["pay.py"],
                        "related_symbols": ["charge"],
                        "test_steps": [{"step_number": 1, "action": "Call charge(100)"}],
                        "expected_results": [{"description": "Returns receipt"}],
                        "human_review_required": False,
                    }
                ]
            }
        },
    )


def test_agent_registered_and_task_types() -> None:
    agent = default_agent_registry.get("test_code_generation")
    assert agent.agent_name == "test_code_generation"
    assert "test_code_generation" in agent.supported_task_types
    assert "pytest_code_generation" in agent.supported_task_types
    assert "regression_test_code_generation" in agent.supported_task_types

    isolated = AgentRegistry()
    isolated.register(TestCodeGenerationAgent())
    assert isolated.get("test_code_generation").agent_version == "1.0.0"


def test_agent_invalid_input_returns_failed() -> None:
    agent = TestCodeGenerationAgent(llm_provider=MockLLMProvider(model="mock-model"))
    res = asyncio.run(
        agent.execute(
            _ctx(),
            AgentTaskInput(
                task_type="test_code_generation",
                parameters={"language": "rust"},
            ),
        )
    )
    assert res.status == AgentStatus.FAILED
    assert res.errors


def test_agent_executes_with_valid_llm_and_timeout_fallback() -> None:
    ctx = _ctx()
    task = AgentTaskInput(task_type="test_code_generation")

    valid_agent = TestCodeGenerationAgent(llm_provider=_ValidCodeLLM())
    res = asyncio.run(valid_agent.execute(ctx, task))
    assert res.status == AgentStatus.SUCCESS
    assert res.model_used == "test-code-llm"
    assert res.structured_output["generation_mode"] == "ai_assisted"
    assert len(res.structured_output["artifacts"]) == 1
    assert res.confidence_score > 0

    slow_agent = TestCodeGenerationAgent(llm_provider=_SlowCodeLLM())
    res_slow = asyncio.run(
        slow_agent.execute(ctx, task, config=AgentExecutionConfig(timeout_seconds=0.05))
    )
    assert res_slow.status == AgentStatus.SUCCESS
    assert res_slow.warnings
    assert res_slow.structured_output["generation_mode"] == "deterministic_fallback"
    assert len(res_slow.structured_output["artifacts"]) == 1
