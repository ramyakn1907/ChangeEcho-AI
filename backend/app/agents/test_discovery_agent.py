"""Specialized Advanced Test Discovery & Coverage Gap Detection Agent."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.test_discovery import TestDiscoveryInput
from app.services.test_discovery_orchestration_service import (
    build_deterministic_test_discovery,
    build_test_discovery_prompt,
    merge_test_discovery_llm_or_fallback,
)


class TestDiscoveryAgent(BaseAgent):
    """Discovers existing repository tests, maps them to sources, and detects coverage gaps."""

    agent_name = "test_discovery"
    agent_description = (
        "Discovers existing repository tests, maps them to source files/symbols, integrates execution "
        "history, and detects test coverage gaps without executing repository code."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "test_discovery",
        "test_coverage_gap_analysis",
        "existing_test_analysis",
        "test_coverage_mapping",
    )

    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        self.validate_task_input(task_input)

        raw_params = dict(task_input.parameters)
        raw_params.setdefault("analysis_id", context.analysis_id)

        try:
            validated_input = TestDiscoveryInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Test Discovery task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_output = build_deterministic_test_discovery(context, validated_input)
        warnings: list[str] = []
        model_used: str | None = None
        final_output = fallback_output

        prompt = build_test_discovery_prompt(context, fallback_output)
        timeout = config.timeout_seconds if config else 30.0
        try:
            llm_resp = await self.invoke_llm(
                prompt=prompt,
                system_prompt=(
                    "You are the ChangeEcho AI Test Discovery & Coverage Gap Agent. "
                    "Summarize discovery and gap recommendations strictly in valid JSON."
                ),
                timeout_seconds=timeout,
            )
            model_used = llm_resp.model
            final_output, merge_warnings = merge_test_discovery_llm_or_fallback(
                llm_resp.content,
                fallback_output,
                context,
            )
            warnings.extend(merge_warnings)
        except Exception as exc:
            warnings.append(
                f"LLM unavailable ({exc}); reverted to deterministic test discovery fallback."
            )
            final_output = fallback_output

        structured = final_output.model_dump(mode="json")
        structured["repository_id"] = context.repository_id

        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=final_output.executive_summary,
            structured_output=structured,
            evidence_references=list(final_output.evidence_references),
            confidence_score=final_output.confidence_score,
            warnings=warnings,
            model_used=model_used,
        )
