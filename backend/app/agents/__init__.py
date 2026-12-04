"""ChangeEcho AI extensible multi-agent framework package."""

from app.agents.base import BaseAgent
from app.agents.context import AnalysisContext
from app.agents.exceptions import (
    AgentConfigurationError,
    AgentExecutionTimeoutError,
    AgentFrameworkError,
    AgentNotFoundError,
    AgentResultOverwriteError,
    DuplicateAgentError,
    UnsupportedTaskTypeError,
)
from app.agents.orchestrator import AgentOrchestrator
from app.agents.registry import AgentRegistry, default_agent_registry
from app.agents.schemas import (
    AgentExecutionConfig,
    AgentExecutionRecordResponse,
    AgentExecutionRequest,
    AgentInfoResponse,
    AgentResult,
    AgentStatus,
    AgentTaskInput,
    ExecuteAgentsRequest,
    ExecutionPolicy,
    OrchestratedExecutionSummary,
)

__all__ = [
    "AgentConfigurationError",
    "AgentExecutionConfig",
    "AgentExecutionRecordResponse",
    "AgentExecutionRequest",
    "AgentExecutionTimeoutError",
    "AgentFrameworkError",
    "AgentInfoResponse",
    "AgentNotFoundError",
    "AgentOrchestrator",
    "AgentRegistry",
    "AgentResult",
    "AgentResultOverwriteError",
    "AgentStatus",
    "AgentTaskInput",
    "AnalysisContext",
    "BaseAgent",
    "DuplicateAgentError",
    "ExecuteAgentsRequest",
    "ExecutionPolicy",
    "OrchestratedExecutionSummary",
    "UnsupportedTaskTypeError",
    "default_agent_registry",
]
