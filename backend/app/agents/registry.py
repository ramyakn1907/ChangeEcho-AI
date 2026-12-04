"""Agent registry for registration, discovery, and task-type filtering."""

from __future__ import annotations

from app.agents.base import BaseAgent
from app.agents.exceptions import (
    AgentConfigurationError,
    AgentNotFoundError,
    DuplicateAgentError,
)
from app.agents.schemas import AgentInfoResponse


class AgentRegistry:
    """Thread-safe in-memory registry of BaseAgent instances."""

    def __init__(self) -> None:
        self._agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent) -> None:
        """Validate and register an agent by unique agent_name."""
        if not isinstance(agent, BaseAgent):
            raise AgentConfigurationError("Registered object must inherit from BaseAgent.")
        name = getattr(agent, "agent_name", "").strip()
        version = getattr(agent, "agent_version", "").strip()
        supported = getattr(agent, "supported_task_types", ())

        if not name:
            raise AgentConfigurationError("Agent must define a non-empty agent_name.")
        if not version:
            raise AgentConfigurationError(f"Agent '{name}' must define a non-empty agent_version.")
        if not supported:
            raise AgentConfigurationError(
                f"Agent '{name}' must define at least one supported_task_types entry."
            )
        if name in self._agents:
            raise DuplicateAgentError(f"Agent '{name}' is already registered.")

        self._agents[name] = agent

    def get(self, agent_name: str) -> BaseAgent:
        """Retrieve a registered agent by name or raise AgentNotFoundError."""
        agent = self._agents.get(agent_name)
        if agent is None:
            raise AgentNotFoundError(f"Agent '{agent_name}' is not registered.")
        return agent

    def list_agents(self) -> list[AgentInfoResponse]:
        """Return metadata for all registered agents sorted by name."""
        return [
            AgentInfoResponse(
                agent_name=a.agent_name,
                agent_description=a.agent_description,
                agent_version=a.agent_version,
                supported_task_types=list(a.supported_task_types),
            )
            for a in sorted(self._agents.values(), key=lambda item: item.agent_name)
        ]

    def filter_by_task_type(self, task_type: str) -> list[BaseAgent]:
        """Return all registered agents supporting task_type."""
        return [
            a
            for a in sorted(self._agents.values(), key=lambda item: item.agent_name)
            if a.supports_task_type(task_type)
        ]

    def unregister(self, agent_name: str) -> None:
        """Remove an agent from the registry if present."""
        self._agents.pop(agent_name, None)

    def clear(self) -> None:
        """Remove all registered agents."""
        self._agents.clear()


default_agent_registry = AgentRegistry()
