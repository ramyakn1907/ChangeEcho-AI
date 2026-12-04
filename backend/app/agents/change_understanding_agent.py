"""Specialized Change Understanding Agent for ChangeEcho AI."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.change_understanding import ChangeUnderstandingInput
from app.services.change_understanding_service import (
    build_change_understanding_prompt,
    build_deterministic_change_understanding,
    merge_llm_response_or_fallback,
)


class ChangeUnderstandingAgent(BaseAgent):
    """Understands code changes and explains their potential behavioral implications."""

    agent_name = "change_understanding"
    agent_description = (
        "Understands code changes and explains their potential behavioral implications."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "change_understanding",
        "change_summary",
        "behavioral_analysis",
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
        if not raw_params.get("file_filters") and task_input.target_components:
            raw_params["file_filters"] = list(task_input.target_components)

        try:
            validated_input = ChangeUnderstandingInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Change Understanding task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_output = build_deterministic_change_understanding(context, validated_input)
        warnings: list[str] = []
        model_used: str | None = None
        final_output = fallback_output

        if context.changed_files or context.changed_symbols:
            prompt = build_change_understanding_prompt(context, validated_input)
            timeout = config.timeout_seconds if config else 30.0
            try:
                llm_resp = await self.invoke_llm(
                    prompt=prompt,
                    system_prompt=(
                        "You are the ChangeEcho AI Change Understanding Agent. "
                        "Explain code changes concisely in valid JSON without inventing evidence."
                    ),
                    timeout_seconds=timeout,
                )
                model_used = llm_resp.model
                final_output, merge_warnings = merge_llm_response_or_fallback(
                    llm_resp.content,
                    fallback_output,
                )
                warnings.extend(merge_warnings)
            except Exception as exc:
                warnings.append(
                    f"LLM unavailable ({exc}); reverted to rule-based deterministic fallback."
                )
                final_output = fallback_output

        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=final_output.executive_summary,
            structured_output=final_output.model_dump(mode="json"),
            evidence_references=[r.reference_id for r in final_output.evidence_references],
            confidence_score=final_output.confidence_assessment,
            warnings=warnings,
            model_used=model_used,
        )
