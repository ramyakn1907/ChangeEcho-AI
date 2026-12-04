"""Specialized Test Prioritization & Intelligent Regression Selection Agent."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.test_prioritization import TestPriorityInput
from app.services.test_prioritization_orchestration_service import (
    build_deterministic_regression_plan,
    build_test_prioritization_prompt,
    merge_test_prioritization_llm_or_fallback,
)


class TestPrioritizationAgent(BaseAgent):
    """Prioritizes discovered/generated/manual tests and constructs an explainable regression plan."""

    agent_name = "test_prioritization"
    agent_description = (
        "Prioritizes existing and generated tests using evidence-backed impact, risk, and history, "
        "and builds a constrained, explainable regression selection plan."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "test_prioritization",
        "regression_test_selection",
        "targeted_regression_planning",
        "risk_based_test_selection",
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
            validated_input = TestPriorityInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Test Prioritization task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_plan = build_deterministic_regression_plan(context, validated_input)
        warnings: list[str] = []
        model_used: str | None = None
        final_plan = fallback_plan

        prompt = build_test_prioritization_prompt(context, fallback_plan)
        timeout = config.timeout_seconds if config else 30.0
        try:
            llm_resp = await self.invoke_llm(
                prompt=prompt,
                system_prompt=(
                    "You are the ChangeEcho AI Test Prioritization Agent. "
                    "Summarize the deterministic regression plan strictly in valid JSON."
                ),
                timeout_seconds=timeout,
            )
            model_used = llm_resp.model
            final_plan, merge_warnings = merge_test_prioritization_llm_or_fallback(
                llm_resp.content,
                fallback_plan,
                context,
            )
            warnings.extend(merge_warnings)
        except Exception as exc:
            warnings.append(
                f"LLM unavailable ({exc}); reverted to deterministic prioritization fallback."
            )
            final_plan = fallback_plan

        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=final_plan.executive_summary,
            structured_output=final_plan.model_dump(mode="json"),
            evidence_references=list(final_plan.evidence_references),
            confidence_score=final_plan.summary.selection_confidence_summary,
            warnings=warnings,
            model_used=model_used,
        )
