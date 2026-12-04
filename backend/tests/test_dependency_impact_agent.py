"""Unit tests for DependencyImpactAgent execution, context reuse, and timeouts."""

import asyncio

from app.agents.context import AnalysisContext
from app.agents.dependency_impact_agent import DependencyImpactAgent
from app.agents.registry import AgentRegistry
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.services.graph_service import build_repository_graph, serialize_graph
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _StructuredDepLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        assert "change_understanding_summary" in prompt
        return LLMResponse(
            content=(
                '{"executive_summary": "AI dependency reasoning.", '
                '"investigation_recommendations": ["Test order.place"], '
                '"key_propagation_notes": ["pay.charge -> order.place"]}'
            ),
            model="test-llm",
            provider="custom",
        )


class _SlowLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        await asyncio.sleep(2.0)
        return LLMResponse(content="{}", model="slow", provider="custom")


def _sample_ctx(with_change_understanding: bool = False) -> AnalysisContext:
    snap = {
        "pay.py": "def charge(x: int) -> int:\n    return x\n",
        "order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
    }
    serialized = serialize_graph(build_repository_graph(snap, "repo").graph)
    ctx = AnalysisContext(
        analysis_id=7,
        repository_id=1,
        changed_files=[{"file_path": "pay.py", "change_type": "modified"}],
        changed_symbols=[
            {"file_path": "pay.py", "symbol_name": "charge", "qualified_name": "charge", "symbol_type": "function"}
        ],
        execution_metadata={
            "graph_nodes": serialized["nodes"],
            "graph_edges": serialized["edges"],
        },
    )
    if with_change_understanding:
        ctx.add_agent_result(
            AgentResult(
                agent_name="change_understanding",
                status=AgentStatus.SUCCESS,
                summary="charge signature changed",
                confidence_score=85.0,
            )
        )
    return ctx


def test_agent_registration_and_mock_execution() -> None:
    reg = AgentRegistry()
    agent = DependencyImpactAgent(llm_provider=MockLLMProvider("mock-model"))
    reg.register(agent)
    assert reg.get("dependency_impact") is agent
    assert "blast_radius_analysis" in agent.supported_task_types

    # Works without Change Understanding Agent result
    res = asyncio.run(
        agent.execute(_sample_ctx(False), AgentTaskInput(task_type="dependency_analysis"))
    )
    assert res.status == AgentStatus.SUCCESS
    assert res.structured_output["analysis_mode"] == "deterministic_fallback"
    assert res.model_used == "mock-model"


def test_agent_uses_change_understanding_and_handles_timeout_and_invalid_input() -> None:
    ai_agent = DependencyImpactAgent(llm_provider=_StructuredDepLLM())
    res_ai = asyncio.run(
        ai_agent.execute(_sample_ctx(True), AgentTaskInput(task_type="impact_reasoning"))
    )
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["analysis_mode"] == "ai_assisted"

    slow_agent = DependencyImpactAgent(llm_provider=_SlowLLM())
    res_timeout = asyncio.run(
        slow_agent.execute(
            _sample_ctx(False),
            AgentTaskInput(task_type="blast_radius_analysis"),
            config=AgentExecutionConfig(timeout_seconds=0.05),
        )
    )
    assert res_timeout.status == AgentStatus.SUCCESS
    assert res_timeout.structured_output["analysis_mode"] == "deterministic_fallback"
    assert any("fallback" in w.lower() for w in res_timeout.warnings)

    bad_res = asyncio.run(
        slow_agent.execute(
            _sample_ctx(False),
            AgentTaskInput(task_type="dependency_analysis", parameters={"traversal_depth": 99}),
        )
    )
    assert bad_res.status == AgentStatus.FAILED
