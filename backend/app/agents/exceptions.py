"""Custom exceptions for the ChangeEcho AI multi-agent framework."""


class AgentFrameworkError(Exception):
    """Base exception for all multi-agent framework errors."""


class DuplicateAgentError(AgentFrameworkError):
    """Raised when registering an agent with a name that is already registered."""


class AgentNotFoundError(AgentFrameworkError):
    """Raised when a requested agent name is not found in the registry."""


class AgentConfigurationError(AgentFrameworkError):
    """Raised when an agent's metadata or configuration is invalid."""


class UnsupportedTaskTypeError(AgentFrameworkError):
    """Raised when an agent is invoked with an unsupported task_type."""


class AgentResultOverwriteError(AgentFrameworkError):
    """Raised when attempting to silently overwrite an existing agent result in AnalysisContext."""


class AgentExecutionTimeoutError(AgentFrameworkError):
    """Raised when an agent execution exceeds its configured timeout."""
