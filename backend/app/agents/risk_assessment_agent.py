"""Specialized Risk Assessment Agent for ChangeEcho AI."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.risk_assessment import RiskAssessmentInput
from app.services.risk_assessment_service import (
    build_deterministic_risk_assessment,
    build_risk_assessment_prompt,
    merge_risk_llm_or_fallback,
)


class RiskAssessmentAgent(BaseAgent):
    """Interprets change impact, evidence quality, and risk findings to recommend mitigations."""

    agent_name = "risk_assessment"
    agent_description = (
        "Interprets software change risks, evaluates release readiness, and recommends mitigations."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "risk_assessment",
        "release_risk_analysis",
        "risk_mitigation",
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
            validated_input = RiskAssessmentInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Risk Assessment task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_output = build_deterministic_risk_assessment(context, validated_input)
        warnings: list[str] = []
        model_used: str | None = None
        final_output = fallback_output

        if fallback_output.risk_items:
            prompt = build_risk_assessment_prompt(context, fallback_output)
            timeout = config.timeout_seconds if config else 30.0
            try:
                llm_resp = await self.invoke_llm(
                    prompt=prompt,
                    system_prompt=(
                        "You are the ChangeEcho AI Risk Assessment Agent. "
                        "Explain risk findings and release readiness strictly in valid JSON."
                    ),
                    timeout_seconds=timeout,
                )
                model_used = llm_resp.model
                final_output, merge_warnings = merge_risk_llm_or_fallback(
                    llm_resp.content,
                    fallback_output,
                    context,
                )
                warnings.extend(merge_warnings)
            except Exception as exc:
                warnings.append(
                    f"LLM unavailable ({exc}); reverted to deterministic risk fallback."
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
