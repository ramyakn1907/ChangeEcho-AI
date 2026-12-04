"""Unit tests for TestDiscoveryAgent registration, execution, and LLM fallback."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.agents.context import AnalysisContext
from app.agents.registry import default_agent_registry
from app.agents.schemas import AgentStatus, AgentTaskInput
from app.agents.test_discovery_agent import TestDiscoveryAgent
from app.services.llm.base import LLMProvider, LLMResponse, MockLLMProvider


class _ValidDiscoveryLLM(LLMProvider):
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=(
                '{"executive_summary": "AI test discovery summary.", '
                '"recommendations": ["Add edge tests for pay.py."], '
                '"referenced_test_ids": ["tests/test_pay.py::test_charge_ok"], '
                '"referenced_source_files": ["pay.py"]}'
            ),
            model="test-disc-llm",
            provider="custom",
        )


def test_discovery_agent_registration_and_llm_fallback(tmp_path: Path) -> None:
    reg = default_agent_registry.get("test_discovery")
    assert reg.agent_name == "test_discovery"
    assert reg.agent_version == "1.0.0"

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_pay.py").write_text(
        "from pay import charge\ndef test_charge_ok():\n    assert charge(10) == 10\n",
        encoding="utf-8",
    )

    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[{"file_path": "pay.py"}, {"file_path": "refund.py"}],
        execution_metadata={"repository_workspace_path": str(tmp_path)},
    )
    task = AgentTaskInput(task_type="test_discovery")

    ai_agent = TestDiscoveryAgent(llm_provider=_ValidDiscoveryLLM())
    res_ai = asyncio.run(ai_agent.execute(ctx, task))
    assert res_ai.status == AgentStatus.SUCCESS
    assert res_ai.structured_output["discovery_mode"] == "ai_assisted"
    assert res_ai.structured_output["summary"]["total_discovered_tests"] == 1

    # MockLLMProvider -> deterministic fallback
    det_agent = TestDiscoveryAgent(llm_provider=MockLLMProvider(model="mock"))
    res_det = asyncio.run(det_agent.execute(ctx, task))
    assert res_det.status == AgentStatus.SUCCESS
    assert res_det.structured_output["discovery_mode"] == "deterministic_fallback"
    assert res_det.warnings
