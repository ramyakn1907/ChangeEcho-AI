"""Unit tests for agent_execution_service context building and DB persistence."""

import asyncio

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agents.schemas import AgentExecutionRequest, AgentStatus, AgentTaskInput
from app.db.models import AgentExecution, Analysis, AnalysisStatus, Repository, RepositorySourceType
from app.db.session import Base
from app.services.agent_execution_service import (
    build_analysis_context,
    execute_agents_for_analysis,
    list_agent_executions,
)


def test_build_context_and_persist_agent_executions() -> None:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with TestingSession() as db:
        repo = Repository(name="agent-svc-repo", source_type=RepositorySourceType.ZIP)
        db.add(repo)
        db.flush()
        analysis = Analysis(repository_id=repo.id, status=AnalysisStatus.COMPLETED)
        db.add(analysis)
        db.commit()
        aid = analysis.id

        ctx = build_analysis_context(db, aid)
        assert ctx.analysis_id == aid
        assert ctx.repository_metadata["name"] == "agent-svc-repo"

        summary = asyncio.run(
            execute_agents_for_analysis(
                db=db,
                analysis_id=aid,
                requests=[
                    AgentExecutionRequest(
                        agent_name="context_diagnostic",
                        task_input=AgentTaskInput(task_type="diagnostic_summary"),
                    )
                ],
            )
        )
        assert summary.overall_status == AgentStatus.SUCCESS
        assert summary.succeeded == 1

        rows = list_agent_executions(db, aid)
        assert len(rows) == 1
        assert rows[0].agent_name == "context_diagnostic"
        assert rows[0].execution_status == "success"
        assert rows[0].confidence_score == 100.0
        assert db.query(AgentExecution).filter_by(analysis_id=aid).count() == 1

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
