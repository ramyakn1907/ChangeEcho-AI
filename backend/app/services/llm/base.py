"""Replaceable LLM provider adapter interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class LLMResponse:
    """Standardized response returned by any LLM provider adapter."""

    content: str
    model: str
    provider: str


class LLMProvider(ABC):
    """Abstract base class for API-based LLM provider adapters."""

    @abstractmethod
    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        """Generate a completion for the given prompt."""


class MockLLMProvider(LLMProvider):
    """Deterministic mock provider for local development without external API keys."""

    def __init__(self, model: str) -> None:
        self.model = model

    async def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        return LLMResponse(
            content=f"[mock:{self.model}] Received prompt ({len(prompt)} chars).",
            model=self.model,
            provider="mock",
        )


def get_llm_provider(settings: Settings) -> LLMProvider:
    """Instantiate the configured LLM provider adapter."""
    provider = settings.LLM_PROVIDER.lower()
    if provider == "mock":
        return MockLLMProvider(model=settings.LLM_MODEL)
    raise NotImplementedError(
        f"LLM provider '{settings.LLM_PROVIDER}' adapter is not wired yet. "
        "Set LLM_PROVIDER=mock for initial development."
    )
