"""Shared, typed AnalysisContext consumed by all ChangeEcho AI agents."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.agents.exceptions import AgentResultOverwriteError
from app.agents.schemas import AgentResult


class AnalysisContext(BaseModel):
    """Immutable-safe shared context for multi-agent execution on an analysis."""

    analysis_id: int
    repository_id: int
    repository_metadata: dict[str, Any] = Field(default_factory=dict)
    changed_files: list[dict[str, Any]] = Field(default_factory=list)
    changed_symbols: list[dict[str, Any]] = Field(default_factory=list)
    dependency_graph_summary: dict[str, Any] = Field(default_factory=dict)
    impact_findings: list[dict[str, Any]] = Field(default_factory=list)
    evidence_records: list[dict[str, Any]] = Field(default_factory=list)
    risk_findings: list[dict[str, Any]] = Field(default_factory=list)
    previous_agent_results: dict[str, AgentResult] = Field(default_factory=dict)
    execution_metadata: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

    def add_agent_result(self, result: AgentResult) -> None:
        """Store an agent's result without allowing silent overwrites."""
        if result.agent_name in self.previous_agent_results:
            raise AgentResultOverwriteError(
                f"Result for agent '{result.agent_name}' already exists in AnalysisContext."
            )
        self.previous_agent_results[result.agent_name] = result

    def get_agent_result(self, agent_name: str) -> AgentResult | None:
        """Retrieve a previously stored AgentResult by agent_name."""
        return self.previous_agent_results.get(agent_name)

    def has_agent_result(self, agent_name: str) -> bool:
        """Return True if an agent result has already been recorded."""
        return agent_name in self.previous_agent_results

    def to_json_dict(self) -> dict[str, Any]:
        """Serialize context to a JSON-compatible dictionary."""
        return self.model_dump(mode="json")
