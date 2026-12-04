"""Specialized Test Case Generation Agent for ChangeEcho AI."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.test_case_generation import TestCaseGenerationInput
from app.services.test_case_generation_service import (
    build_deterministic_test_cases,
    build_test_case_generation_prompt,
    merge_test_case_llm_or_fallback,
)


class TestCaseGenerationAgent(BaseAgent):
    """Converts test strategy recommendations into detailed, structured, reviewable test cases."""

    agent_name = "test_case_generation"
    agent_description = (
        "Generates structured, validated, evidence-grounded test cases from test strategy recommendations."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "test_case_generation",
        "regression_test_case_generation",
        "api_test_case_generation",
        "integration_test_case_generation",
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
            validated_input = TestCaseGenerationInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Test Case Generation task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_output = build_deterministic_test_cases(context, validated_input)
        warnings: list[str] = []
        model_used: str | None = None
        final_output = fallback_output

        if fallback_output.test_cases:
            prompt = build_test_case_generation_prompt(context, fallback_output)
            timeout = config.timeout_seconds if config else 30.0
            try:
                llm_resp = await self.invoke_llm(
                    prompt=prompt,
                    system_prompt=(
                        "You are the ChangeEcho AI Test Case Generation Agent. "
                        "Summarize generated test cases strictly in valid JSON."
                    ),
                    timeout_seconds=timeout,
                )
                model_used = llm_resp.model
                final_output, merge_warnings = merge_test_case_llm_or_fallback(
                    llm_resp.content,
                    fallback_output,
                    context,
                )
                warnings.extend(merge_warnings)
            except Exception as exc:
                warnings.append(
                    f"LLM unavailable ({exc}); reverted to deterministic test case fallback."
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
