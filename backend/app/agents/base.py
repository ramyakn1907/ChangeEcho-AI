"""Abstract BaseAgent interface with safe LLM provider integration."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod

from app.agents.context import AnalysisContext
from app.agents.exceptions import AgentExecutionTimeoutError, UnsupportedTaskTypeError
from app.agents.schemas import AgentExecutionConfig, AgentResult, AgentTaskInput
from app.core.config import get_settings
from app.services.github_service import sanitize_message
from app.services.llm.base import LLMProvider, LLMResponse, get_llm_provider


class BaseAgent(ABC):
    """Abstract base class for all specialized ChangeEcho AI agents."""

    agent_name: str
    agent_description: str
    agent_version: str = "0.1.0"
    supported_task_types: tuple[str, ...] = ()

    def __init__(self, llm_provider: LLMProvider | None = None) -> None:
        self._llm_provider = llm_provider

    def get_llm_provider(self) -> LLMProvider:
        """Return the injected LLMProvider or instantiate the configured provider."""
        if self._llm_provider is not None:
            return self._llm_provider
        return get_llm_provider(get_settings())

    def supports_task_type(self, task_type: str) -> bool:
        """Return True if this agent supports task_type."""
        return task_type in self.supported_task_types

    def validate_task_input(self, task_input: AgentTaskInput) -> None:
        """Validate that task_input.task_type is supported by this agent."""
        if not self.supports_task_type(task_input.task_type):
            raise UnsupportedTaskTypeError(
                f"Agent '{self.agent_name}' does not support task_type '{task_input.task_type}'."
            )

    async def invoke_llm(
        self,
        prompt: str,
        system_prompt: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> LLMResponse:
        """Invoke the configured LLMProvider safely with timeout and secret scrubbing."""
        provider = self.get_llm_provider()
        settings = get_settings()
        try:
            return await asyncio.wait_for(
                provider.generate(prompt=prompt, system_prompt=system_prompt),
                timeout=timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise AgentExecutionTimeoutError(
                f"LLM invocation timed out after {timeout_seconds}s for agent '{self.agent_name}'."
            ) from exc
        except Exception as exc:
            safe_msg = sanitize_message(str(exc), settings.LLM_API_KEY or None)
            raise RuntimeError(f"LLM provider error: {safe_msg}") from exc

    @abstractmethod
    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        """Execute the agent's task against the shared AnalysisContext."""
