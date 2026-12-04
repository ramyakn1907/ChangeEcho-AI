"""Specialized Execution Analytics & Historical Regression Intelligence Agent."""

from __future__ import annotations

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentStatus, AgentTaskInput
from app.schemas.execution_analytics import ExecutionAnalyticsRequest
from app.services.execution_analytics_orchestration_service import (
    build_deterministic_execution_analytics,
    build_execution_analytics_prompt,
    merge_execution_analytics_llm_or_fallback,
)


class ExecutionAnalyticsAgent(BaseAgent):
    """Analyzes historical test executions to compute reliability, flakiness, trends, and patterns."""

    agent_name = "execution_analytics"
    agent_description = (
        "Computes historical test execution analytics, reliability scores, potential flaky-test "
        "candidates, duration metrics, and regression patterns."
    )
    agent_version = "1.0.0"
    supported_task_types = (
        "execution_analytics",
        "historical_regression_analysis",
        "flaky_test_detection",
        "test_reliability_analysis",
        "execution_trend_analysis",
    )

    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        self.validate_task_input(task_input)

        try:
            validated_req = ExecutionAnalyticsRequest.model_validate(dict(task_input.parameters))
        except ValidationError as exc:
            return AgentResult(
                agent_name=self.agent_name,
                agent_version=self.agent_version,
                status=AgentStatus.FAILED,
                summary="Invalid Execution Analytics task input.",
                errors=[str(exc)],
                confidence_score=0.0,
            )

        fallback_out = build_deterministic_execution_analytics(context, validated_req)
        warnings: list[str] = []
        model_used: str | None = None
        final_out = fallback_out

        prompt = build_execution_analytics_prompt(fallback_out)
        timeout = config.timeout_seconds if config else 30.0
        try:
            llm_resp = await self.invoke_llm(
                prompt=prompt,
                system_prompt=(
                    "You are the ChangeEcho AI Execution Analytics Agent. "
                    "Summarize analytics strictly in valid JSON without changing metrics."
                ),
                timeout_seconds=timeout,
            )
            model_used = llm_resp.model
            final_out, merge_warnings = merge_execution_analytics_llm_or_fallback(
                llm_resp.content, fallback_out
            )
            warnings.extend(merge_warnings)
        except Exception as exc:
            warnings.append(
                f"LLM unavailable ({exc}); reverted to deterministic execution analytics fallback."
            )
            final_out = fallback_out

        conf = 80.0 if final_out.summary.sample_size >= 5 else 45.0 if final_out.summary.sample_size > 0 else 20.0
        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=final_out.executive_summary,
            structured_output=final_out.model_dump(mode="json"),
            evidence_references=list(final_out.evidence_references),
            confidence_score=conf,
            warnings=warnings,
            model_used=model_used,
        )
