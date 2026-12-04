"""Specialized Dependency & Impact Reasoning Agent for ChangeEcho AI."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.dependency_impact import DependencyImpactInput
from app.services.dependency_impact_service import (
    build_dependency_impact_prompt,
    build_deterministic_dependency_impact,
    merge_dependency_llm_or_fallback,
)


class DependencyImpactAgent(BaseAgent):
    """Analyzes dependency relationships and reasons about downstream impact and change blast radius."""

    agent_name = "dependency_impact"
    agent_description = (
        "Analyzes dependency relationships and reasons about downstream impact and change blast radius."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "dependency_analysis",
        "impact_reasoning",
        "blast_radius_analysis",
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
            validated_input = DependencyImpactInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Dependency & Impact Reasoning task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_output = build_deterministic_dependency_impact(context, validated_input)
        warnings: list[str] = []
        model_used: str | None = None
        final_output = fallback_output

        if fallback_output.changed_components:
            prompt = build_dependency_impact_prompt(context, fallback_output)
            timeout = config.timeout_seconds if config else 30.0
            try:
                llm_resp = await self.invoke_llm(
                    prompt=prompt,
                    system_prompt=(
                        "You are the ChangeEcho AI Dependency & Impact Reasoning Agent. "
                        "Reason strictly from the provided graph paths and findings in valid JSON."
                    ),
                    timeout_seconds=timeout,
                )
                model_used = llm_resp.model
                final_output, merge_warnings = merge_dependency_llm_or_fallback(
                    llm_resp.content,
                    fallback_output,
                )
                warnings.extend(merge_warnings)
            except Exception as exc:
                warnings.append(
                    f"LLM unavailable ({exc}); reverted to deterministic graph reasoning fallback."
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
