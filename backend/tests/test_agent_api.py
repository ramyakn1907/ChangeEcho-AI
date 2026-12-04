"""API integration tests for Multi-Agent discovery and execution endpoints."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, AnalysisStatus, Repository, RepositorySourceType
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_agent_api.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client, TestingSession
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_agent_discovery_execution_and_error_handling(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    # List & get built-in diagnostic agent
    list_resp = client.get("/api/v1/agents")
    assert list_resp.status_code == 200
    names = {a["agent_name"] for a in list_resp.json()}
    assert "context_diagnostic" in names

    detail_resp = client.get("/api/v1/agents/context_diagnostic")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["agent_version"] == "0.1.0"

    assert client.get("/api/v1/agents/nonexistent_agent").status_code == 404
    assert client.get("/api/v1/analyses/999999/agents").status_code == 404

    with TestingSession() as db:
        repo = Repository(name="api-agent-repo", source_type=RepositorySourceType.ZIP)
        db.add(repo)
        db.flush()
        analysis = Analysis(repository_id=repo.id, status=AnalysisStatus.COMPLETED)
        db.add(analysis)
        db.commit()
        aid = analysis.id

    # Missing agent & unsupported task_type
    assert (
        client.post(
            f"/api/v1/analyses/{aid}/agents/execute",
            json={
                "requests": [
                    {"agent_name": "missing_agent", "task_input": {"task_type": "diagnostic_summary"}}
                ]
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/analyses/{aid}/agents/execute",
            json={
                "requests": [
                    {"agent_name": "context_diagnostic", "task_input": {"task_type": "bad_task"}}
                ]
            },
        ).status_code
        == 422
    )

    # Valid execution
    exec_resp = client.post(
        f"/api/v1/analyses/{aid}/agents/execute",
        json={
            "requests": [
                {
                    "agent_name": "context_diagnostic",
                    "task_input": {"task_type": "diagnostic_summary"},
                }
            ]
        },
    )
    assert exec_resp.status_code == 200
    exec_data = exec_resp.json()
    assert exec_data["overall_status"] == "success"
    assert exec_data["succeeded"] == 1

    # Persisted execution history
    hist_resp = client.get(f"/api/v1/analyses/{aid}/agents")
    assert hist_resp.status_code == 200
    hist = hist_resp.json()
    assert len(hist) == 1
    assert hist[0]["agent_name"] == "context_diagnostic"
    assert hist[0]["execution_status"] == "success"
