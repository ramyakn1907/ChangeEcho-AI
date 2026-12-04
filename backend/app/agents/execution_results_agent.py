"""Specialized Execution Results Analysis & Intelligent Test Reporting Agent."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.execution_analysis import ExecutionAnalysisInput
from app.services.execution_analysis_service import (
    build_deterministic_execution_analysis,
    build_execution_analysis_prompt,
    merge_execution_analysis_llm_or_fallback,
)


class ExecutionResultsAgent(BaseAgent):
    """Analyzes persisted sandbox execution outputs, classifies failures, and produces reports."""

    agent_name = "execution_results"
    agent_description = (
        "Analyzes Docker sandbox test execution outputs, classifies failures, correlates changes, "
        "and generates evidence-backed root cause hypotheses and reports."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "execution_results_analysis",
        "test_failure_analysis",
        "regression_analysis",
        "execution_report_generation",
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
            validated_input = ExecutionAnalysisInput.model_validate(raw_params)
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Execution Results Analysis task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        try:
            fallback_output = build_deterministic_execution_analysis(context, validated_input)
        except ValueError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Target test execution not found in analysis context.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        warnings: list[str] = []
        model_used: str | None = None
        final_output = fallback_output

        prompt = build_execution_analysis_prompt(context, fallback_output)
        timeout = config.timeout_seconds if config else 30.0
        try:
            llm_resp = await self.invoke_llm(
                prompt=prompt,
                system_prompt=(
                    "You are the ChangeEcho AI Execution Results Analysis Agent. "
                    "Summarize execution findings strictly in valid JSON without inventing root causes."
                ),
                timeout_seconds=timeout,
            )
            model_used = llm_resp.model
            final_output, merge_warnings = merge_execution_analysis_llm_or_fallback(
                llm_resp.content,
                fallback_output,
                context,
            )
            warnings.extend(merge_warnings)
        except Exception as exc:
            warnings.append(
                f"LLM unavailable ({exc}); reverted to deterministic execution analysis fallback."
            )
            final_output = fallback_output

        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=final_output.executive_summary,
            structured_output=final_output.model_dump(mode="json"),
            evidence_references=list(final_output.evidence_references),
            confidence_score=final_output.confidence_score,
            warnings=warnings,
            model_used=model_used,
        )
