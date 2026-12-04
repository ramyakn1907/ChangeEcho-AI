"""Unit tests for ExecutionResultsAgent registration, LLM validation, and deterministic fallback."""

from __future__ import annotations

import asyncio

from app.agents.context import AnalysisContext
from app.agents.execution_results_agent import ExecutionResultsAgent
from app.agents.registry import default_agent_registry
from app.agents.schemas import AgentExecutionConfig, AgentStatus, AgentTaskInput
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidOverlayLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI execution summary.", '
                '"additional_recommendations": ["Inspect pay.py diff."], '
                '"referenced_files": ["pay.py"], '
                '"referenced_failure_ids": ["fail_1"], '
                '"referenced_hypothesis_ids": ["hyp_1"]}'
            ),
            model="test-exec-llm",
            provider="custom",
        )


class _HallucinatingLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "Bad", '
                '"additional_recommendations": [], '
                '"referenced_files": ["nonexistent.py"], '
                '"referenced_failure_ids": ["fail_1"], '
                '"referenced_hypothesis_ids": []}'
            ),
            model="bad-llm",
            provider="custom",
        )


def _ctx() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=5,
        repository_id=1,
        changed_files=[{"id": 1, "file_path": "pay.py", "change_type": "modified"}],
        changed_symbols=[
            {"id": 2, "file_path": "pay.py", "symbol_name": "charge", "signature_changed": True}
        ],
        execution_metadata={
            "test_executions": [
                {
                    "id": 11,
                    "analysis_id": 5,
                    "execution_status": "completed",
                    "exit_code": 1,
                    "stdout": "FAILED tests/test_pay.py::test_charge - AssertionError: 1 != 2\n1 failed in 0.01s\n",
                    "stderr": "",
                    "output_truncated": False,
                    "timed_out": False,
                    "execution_summary_json": {"total_tests": 1, "failed": 1},
                }
            ],
            "test_results_by_execution": {"11": []},
            "generated_test_codes": [],
        },
    )


def test_agent_registered_and_valid_or_fallback_execution() -> None:
    reg_agent = default_agent_registry.get("execution_results")
    assert reg_agent.agent_name == "execution_results"
    assert reg_agent.agent_version == "1.0.0"

    ctx = _ctx()
    task = AgentTaskInput(
        task_type="execution_results_analysis",
        parameters={"execution_id": 11},
    )

    ai_agent = ExecutionResultsAgent(llm_provider=_ValidOverlayLLM())
    res_ai = asyncio.run(ai_agent.execute(ctx, task))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["analysis_mode"] == "ai_assisted"
    assert res_ai.structured_output["failure_analyses"][0]["failure_category"] == "ASSERTION_FAILURE"

    # Malformed LLM (MockLLMProvider) -> deterministic_fallback
    mock_agent = ExecutionResultsAgent(llm_provider=MockLLMProvider(model="mock"))
    res_mock = asyncio.run(mock_agent.execute(ctx, task))
    assert res_mock.status == AgentStatus.SUCCESS
    assert res_mock.structured_output["analysis_mode"] == "deterministic_fallback"
    assert res_mock.warnings

    # Unsupported hypothesis/file reference -> deterministic_fallback
    hal_agent = ExecutionResultsAgent(llm_provider=_HallucinatingLLM())
    res_hal = asyncio.run(hal_agent.execute(ctx, task, config=AgentExecutionConfig(timeout_seconds=5.0)))
    assert res_hal.status == AgentStatus.SUCCESS
    assert res_hal.structured_output["analysis_mode"] == "deterministic_fallback"
    assert any("unknown" in w.lower() for w in res_hal.warnings)
