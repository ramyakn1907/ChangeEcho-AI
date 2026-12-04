"""Unit tests for shared AnalysisContext serialization and overwrite protection."""

import json

import pytest

from app.agents.context import AnalysisContext
from app.agents.exceptions import AgentResultOverwriteError
from app.agents.schemas import AgentResult, AgentStatus


def test_context_add_retrieve_overwrite_protection_and_json_serialization() -> None:
    ctx = AnalysisContext(
        analysis_id=42,
        repository_id=7,
        repository_metadata={"name": "repo"},
        changed_files=[{"file_path": "app.py", "change_type": "modified"}],
    )

    res = AgentResult(
        agent_name="agent_a",
        status=AgentStatus.SUCCESS,
        summary="Done",
        confidence_score=90.0,
    )
    ctx.add_agent_result(res)
    assert ctx.has_agent_result("agent_a") is True
    assert ctx.get_agent_result("agent_a") == res

    with pytest.raises(AgentResultOverwriteError):
        ctx.add_agent_result(res)

    serialized = ctx.to_json_dict()
    dumped = json.dumps(serialized)
    assert '"analysis_id": 42' in dumped
    assert '"agent_a"' in dumped
