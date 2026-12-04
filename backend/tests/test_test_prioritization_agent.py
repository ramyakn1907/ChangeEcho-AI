"""Unit tests for TestPrioritizationAgent registration, execution, and LLM fallback."""

from __future__ import annotations

import asyncio

from app.agents.context import AnalysisContext
from app.agents.registry import default_agent_registry
from app.agents.schemas import AgentStatus, AgentTaskInput
from app.agents.test_prioritization_agent import TestPrioritizationAgent
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidPriorityLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI regression plan summary.", '
                '"referenced_test_ids": ["tests/test_pay.py::test_ok"], '
                '"referenced_files": ["pay.py"]}'
            ),
            model="test-prio-llm",
            provider="custom",
        )


def test_prioritization_agent_registration_and_fallback() -> None:
    reg = default_agent_registry.get("test_prioritization")
    assert reg.agent_name == "test_prioritization"
    assert reg.agent_version == "1.0.0"

    ctx = AnalysisContext(
        analysis_id=3,
        repository_id=1,
        changed_files=[{"file_path": "pay.py"}],
        execution_metadata={
            "latest_test_discovery_output": {
                "discovered_tests": [
                    {
                        "test_identifier": "tests/test_pay.py::test_ok",
                        "test_file_path": "tests/test_pay.py",
                        "function_or_class_name": "test_ok",
                        "framework": "pytest",
                        "related_source_files": ["pay.py"],
                        "related_source_symbols": [],
                        "evidence_references": ["ast:tests/test_pay.py:test_ok"],
                    }
                ],
                "mappings": [
                    {
                        "test_identifier": "tests/test_pay.py::test_ok",
                        "mapping_method": "DIRECT_IMPORT",
                    }
                ],
            }
        },
    )
    task = AgentTaskInput(task_type="test_prioritization")

    ai_agent = TestPrioritizationAgent(llm_provider=_ValidPriorityLLM())
    res_ai = asyncio.run(ai_agent.execute(ctx, task))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["prioritization_mode"] == "ai_assisted"

    det_agent = TestPrioritizationAgent(llm_provider=MockLLMProvider(model="mock"))
    res_det = asyncio.run(det_agent.execute(ctx, task))
    assert res_det.status == AgentStatus.SUCCESS
    assert res_det.structured_output["prioritization_mode"] == "deterministic_fallback"
    assert res_det.warnings
