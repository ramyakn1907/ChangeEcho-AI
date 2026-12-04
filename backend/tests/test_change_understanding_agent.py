"""Unit tests for ChangeUnderstandingAgent execution, LLM integration, and timeouts."""

import asyncio

from app.agents.change_understanding_agent import ChangeUnderstandingAgent
from app.agents.context import AnalysisContext
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentStatus, AgentTaskInput
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _StructuredJSONLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "Structured AI summary.", '
                '"classification": "API_CHANGE", '
                '"behavioral_implications": ["Signature changed."], '
                '"risks_and_uncertainties": ["Check callers."]}'
            ),
            model="test-llm",
            provider="custom",
        )


class _TimeoutLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        await asyncio.sleep(2.0)
        return LLMResponse(content="{}", model="slow", provider="custom")


def _ctx() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=5,
        repository_id=1,
        changed_files=[
            {
                "id": 1,
                "file_path": "svc.py",
                "change_type": "modified",
                "language": "python",
                "added_lines": 2,
                "deleted_lines": 1,
                "diff_excerpt": "+def f(x=1): return x",
            }
        ],
        changed_symbols=[
            {
                "id": 2,
                "file_path": "svc.py",
                "symbol_name": "f",
                "qualified_name": "f",
                "symbol_type": "function",
                "symbol_change_type": "modified",
                "signature_changed": True,
                "start_line": 1,
                "end_line": 2,
            }
        ],
    )


def test_agent_registration_and_supported_tasks() -> None:
    reg = AgentRegistry()
    agent = ChangeUnderstandingAgent(llm_provider=MockLLMProvider("mock-model"))
    reg.register(agent)
    assert reg.get("change_understanding") is agent
    assert "change_summary" in agent.supported_task_types
    assert "behavioral_analysis" in agent.supported_task_types


def test_agent_execution_with_mock_and_structured_llm() -> None:
    mock_agent = ChangeUnderstandingAgent(llm_provider=MockLLMProvider("mock-model"))
    res_mock = asyncio.run(
        mock_agent.execute(_ctx(), AgentTaskInput(task_type="change_understanding"))
    )
    assert res_mock.status == AgentStatus.SUCCESS
    assert res_mock.structured_output["analysis_mode"] == "deterministic_fallback"
    assert res_mock.model_used == "mock-model"
    assert len(res_mock.warnings) >= 1

    ai_agent = ChangeUnderstandingAgent(llm_provider=_StructuredJSONLLM())
    res_ai = asyncio.run(
        ai_agent.execute(_ctx(), AgentTaskInput(task_type="change_summary"))
    )
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["analysis_mode"] == "ai_assisted"
    assert res_ai.summary == "Structured AI summary."


def test_agent_timeout_falls_back_gracefully_and_invalid_input_fails() -> None:
    from app.agents.schemas import AgentExecutionConfig

    slow_agent = ChangeUnderstandingAgent(llm_provider=_TimeoutLLM())
    res = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(task_type="behavioral_analysis"),
            config=AgentExecutionConfig(timeout_seconds=0.05),
        )
    )
    assert res.status == AgentStatus.SUCCESS
    assert res.structured_output["analysis_mode"] == "deterministic_fallback"
    assert any("fallback" in w.lower() for w in res.warnings)

    bad_res = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(
                task_type="change_understanding",
                parameters={"analysis_depth": "not_valid"},
            ),
        )
    )
    assert bad_res.status == AgentStatus.FAILED
