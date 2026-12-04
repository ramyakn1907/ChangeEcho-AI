"""Async multi-agent orchestrator supporting sequential, bounded-parallel, and failure policies."""

from __future__ import annotations

import asyncio
import time

from app.agents.context import AnalysisContext
from app.agents.exceptions import UnsupportedTaskTypeError
from app.agents.registry import AgentRegistry
from app.agents.schemas import (
    AgentExecutionConfig,
    AgentExecutionRequest,
    AgentResult,
    AgentStatus,
    ExecutionPolicy,
    OrchestratedExecutionSummary,
)
from app.core.config import get_settings
from app.services.github_service import sanitize_message


class AgentOrchestrator:
    """Coordinates execution of registered agents against a shared AnalysisContext."""

    def __init__(self, registry: AgentRegistry) -> None:
        self.registry = registry

    async def _run_single(
        self,
        context: AnalysisContext,
        req: AgentExecutionRequest,
        policy: ExecutionPolicy,
    ) -> AgentResult:
        agent = self.registry.get(req.agent_name)
        agent.validate_task_input(req.task_input)

        cfg = req.config or AgentExecutionConfig(timeout_seconds=policy.timeout_seconds)
        effective_timeout = min(cfg.timeout_seconds, policy.timeout_seconds)
        start = time.perf_counter()

        try:
            result = await asyncio.wait_for(
                agent.execute(context=context, task_input=req.task_input, config=cfg),
                timeout=effective_timeout,
            )
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            if result.execution_duration_ms == 0.0:
                result = result.model_copy(update={"execution_duration_ms": elapsed_ms})
            return result
        except asyncio.TimeoutError:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return AgentResult(
                agent_name=agent.agent_name,
                agent_version=agent.agent_version,
                status=AgentStatus.FAILED,
                summary=f"Agent '{agent.agent_name}' timed out after {effective_timeout}s.",
                errors=[f"Execution timed out after {effective_timeout}s."],
                confidence_score=0.0,
                execution_duration_ms=elapsed_ms,
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            settings = get_settings()
            safe_err = sanitize_message(str(exc), settings.LLM_API_KEY or None)
            return AgentResult(
                agent_name=agent.agent_name,
                agent_version=agent.agent_version,
                status=AgentStatus.FAILED,
                summary=f"Agent '{agent.agent_name}' failed during execution.",
                errors=[safe_err],
                confidence_score=0.0,
                execution_duration_ms=elapsed_ms,
            )

    def _validate_requests(self, requests: list[AgentExecutionRequest]) -> None:
        for req in requests:
            agent = self.registry.get(req.agent_name)
            if not agent.supports_task_type(req.task_input.task_type):
                raise UnsupportedTaskTypeError(
                    f"Agent '{req.agent_name}' does not support task_type '{req.task_input.task_type}'."
                )

    async def run(
        self,
        context: AnalysisContext,
        requests: list[AgentExecutionRequest],
        policy: ExecutionPolicy | None = None,
    ) -> OrchestratedExecutionSummary:
        """Execute requested agents according to ExecutionPolicy and record results in context."""
        effective_policy = policy or ExecutionPolicy()
        self._validate_requests(requests)

        results: list[AgentResult] = []
        warnings: list[str] = []

        if effective_policy.sequential or any(r.depends_on for r in requests):
            # Sequential execution (also enforced when any request declares dependencies)
            halt = False
            for req in requests:
                if halt:
                    agent = self.registry.get(req.agent_name)
                    skipped = AgentResult(
                        agent_name=agent.agent_name,
                        agent_version=agent.agent_version,
                        status=AgentStatus.SKIPPED,
                        summary="Skipped due to earlier agent failure under stop_on_failure policy.",
                        confidence_score=0.0,
                    )
                    context.add_agent_result(skipped)
                    results.append(skipped)
                    continue

                if req.depends_on:
                    dep_failed = any(
                        (context.get_agent_result(dep) is None)
                        or (context.get_agent_result(dep).status == AgentStatus.FAILED)  # type: ignore[union-attr]
                        for dep in req.depends_on
                    )
                    if dep_failed:
                        agent = self.registry.get(req.agent_name)
                        skipped = AgentResult(
                            agent_name=agent.agent_name,
                            agent_version=agent.agent_version,
                            status=AgentStatus.SKIPPED,
                            summary="Skipped because a required dependency agent did not succeed.",
                            confidence_score=0.0,
                        )
                        context.add_agent_result(skipped)
                        results.append(skipped)
                        continue

                res = await self._run_single(context, req, effective_policy)
                context.add_agent_result(res)
                results.append(res)
                warnings.extend(res.warnings)

                if res.status == AgentStatus.FAILED and effective_policy.stop_on_failure:
                    halt = True
        else:
            # Bounded parallel execution for independent agents
            semaphore = asyncio.Semaphore(effective_policy.max_concurrency)

            async def _bounded_run(req: AgentExecutionRequest) -> AgentResult:
                async with semaphore:
                    return await self._run_single(context, req, effective_policy)

            parallel_results = await asyncio.gather(*(_bounded_run(r) for r in requests))
            for res in parallel_results:
                context.add_agent_result(res)
                results.append(res)
                warnings.extend(res.warnings)

        succeeded = sum(1 for r in results if r.status == AgentStatus.SUCCESS)
        partial = sum(1 for r in results if r.status == AgentStatus.PARTIAL)
        failed = sum(1 for r in results if r.status == AgentStatus.FAILED)
        skipped = sum(1 for r in results if r.status == AgentStatus.SKIPPED)

        if failed == len(results) and results:
            overall = AgentStatus.FAILED
        elif failed > 0 or partial > 0 or skipped > 0:
            overall = AgentStatus.PARTIAL
        else:
            overall = AgentStatus.SUCCESS

        return OrchestratedExecutionSummary(
            analysis_id=context.analysis_id,
            overall_status=overall,
            total_requested=len(requests),
            succeeded=succeeded,
            partial=partial,
            failed=failed,
            skipped=skipped,
            results=results,
            warnings=warnings,
        )
