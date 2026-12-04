"""Unit tests for RiskAssessmentAgent registration, execution, and timeout fallback."""

import asyncio

from app.agents.context import AnalysisContext
from app.agents.registry import AgentRegistry
from app.agents.risk_assessment_agent import RiskAssessmentAgent
from app.agents.schemas import AgentExecutionConfig, AgentStatus, AgentTaskInput
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidRiskLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI release risk summary.", '
                '"release_readiness_note": "Verify order.py before release.", '
                '"additional_mitigations": ["Add billing regression test."], '
                '"referenced_files": ["order.py"], "referenced_finding_ids": [1]}'
            ),
            model="test-llm",
            provider="custom",
        )


class _SlowRiskLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        await asyncio.sleep(2.0)
        return LLMResponse(content="{}", model="slow", provider="custom")


def _ctx() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=5,
        repository_id=1,
        changed_files=[{"file_path": "pay.py", "change_type": "modified"}],
        impact_findings=[
            {
                "id": 1,
                "affected_component": "order.place",
                "affected_file_path": "order.py",
                "impact_score": 75.0,
                "impact_level": "high",
                "impact_type": "direct",
                "evidence_confidence_score": 85.0,
                "impact_path": {"path_nodes": ["pay.charge", "order.place"], "relationship_types": ["CALLS"]},
                "explanation": "Calls pay.charge.",
            }
        ],
        evidence_records=[{"id": 10, "finding_id": 1, "source_reference": "pay.py:charge"}],
        risk_findings=[
            {
                "finding_id": 1,
                "affected_component": "order.place",
                "risk_score": 72.0,
                "risk_level": "high",
                "evidence_confidence_score": 85.0,
                "evidence_strength": "strong",
                "recommendations": ["Test order.place."],
            }
        ],
    )


def test_agent_registration_and_mock_execution() -> None:
    reg = AgentRegistry()
    agent = RiskAssessmentAgent(llm_provider=MockLLMProvider("mock-model"))
    reg.register(agent)
    assert reg.get("risk_assessment") is agent
    assert "release_risk_analysis" in agent.supported_task_types
    assert "risk_mitigation" in agent.supported_task_types

    res = asyncio.run(agent.execute(_ctx(), AgentTaskInput(task_type="risk_assessment")))
    assert res.status == AgentStatus.SUCCESS
    assert res.structured_output["analysis_mode"] == "deterministic_fallback"
    assert res.model_used == "mock-model"


def test_agent_ai_mode_timeout_fallback_and_invalid_input() -> None:
    ai_agent = RiskAssessmentAgent(llm_provider=_ValidRiskLLM())
    res_ai = asyncio.run(ai_agent.execute(_ctx(), AgentTaskInput(task_type="release_risk_analysis")))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["analysis_mode"] == "ai_assisted"

    slow_agent = RiskAssessmentAgent(llm_provider=_SlowRiskLLM())
    res_to = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(task_type="risk_mitigation"),
            config=AgentExecutionConfig(timeout_seconds=0.05),
        )
    )
    assert res_to.status == AgentStatus.SUCCESS
    assert res_to.structured_output["analysis_mode"] == "deterministic_fallback"
    assert any("fallback" in w.lower() for w in res_to.warnings)

    bad_res = asyncio.run(
        slow_agent.execute(
            _ctx(),
            AgentTaskInput(
                task_type="risk_assessment",
                parameters={"require_human_review_threshold": 150.0},
            ),
        )
    )
    assert bad_res.status == AgentStatus.FAILED
