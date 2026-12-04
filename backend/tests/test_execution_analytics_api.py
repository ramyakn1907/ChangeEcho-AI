"""API integration tests for Execution Analytics & Historical Regression Intelligence endpoints."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    AnalysisReport,
    Repository,
    TestExecution,
    TestResult,
)
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_exec_analytics_api.db"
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


def _seed(TestingSession: sessionmaker[Session]) -> tuple[int, int, int, int]:
    with TestingSession() as db:
        repo = Repository(name="ea-repo", source_type="zip")
        db.add(repo)
        db.flush()
        a1 = Analysis(repository_id=repo.id, status="completed")
        a2 = Analysis(repository_id=repo.id, status="completed")
        db.add_all([a1, a2])
        db.flush()

        now = datetime.now(timezone.utc)
        e1 = TestExecution(analysis_id=a1.id, execution_status="completed", created_at=now - timedelta(hours=2))
        e2 = TestExecution(analysis_id=a2.id, execution_status="completed", created_at=now - timedelta(hours=1))
        db.add_all([e1, e2])
        db.flush()
        db.add_all(
            [
                TestResult(execution_id=e1.id, test_name="test_pay", status="passed", duration=1.0),
                TestResult(execution_id=e2.id, test_name="test_pay", status="failed", error_message="AssertionError", duration=2.0),
            ]
        )
        legacy_ea = AnalysisReport(
            analysis_id=a1.id,
            execution_id=e1.id,
            report_type="execution_analysis",
            summary="Existing execution analysis",
            risk_score=0.0,
            report_json={"legacy": True},
        )
        db.add(legacy_ea)
        db.commit()
        return repo.id, a1.id, a2.id, legacy_ea.id


def test_execution_analytics_api_end_to_end_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session
    repo_id, a1_id, a2_id, legacy_ea_id = _seed(TestingSession)

    # Create persisted analytics report for a1
    created = client.post(f"/api/v1/analyses/{a1_id}/execution-analytics")
    assert created.status_code == 201, created.text
    rep_id = created.json()["report_id"]

    # Retrieve latest & by ID
    assert client.get(f"/api/v1/analyses/{a1_id}/execution-analytics").status_code == 200
    assert client.get(f"/api/v1/execution-analytics/{rep_id}").status_code == 200

    # Repository-wide analytics endpoints
    repo_ea = client.get(f"/api/v1/repositories/{repo_id}/execution-analytics")
    assert repo_ea.status_code == 200
    assert repo_ea.json()["summary"]["total_executions"] == 2
    assert repo_ea.json()["summary"]["pass_rate"] == 50.0

    flaky = client.get(f"/api/v1/repositories/{repo_id}/flaky-tests")
    assert flaky.status_code == 200
    assert flaky.json()["total"] == 1

    patterns = client.get(f"/api/v1/repositories/{repo_id}/regression-patterns")
    assert patterns.status_code == 200

    rel = client.get(f"/api/v1/repositories/{repo_id}/test-reliability")
    assert rel.status_code == 200
    assert rel.json()["total"] == 1

    trends = client.get(f"/api/v1/repositories/{repo_id}/execution-trends")
    assert trends.status_code == 200

    comp = client.post(
        f"/api/v1/repositories/{repo_id}/execution-analytics/compare",
        json={"baseline_analysis_id": a1_id, "current_analysis_id": a2_id},
    )
    assert comp.status_code == 200
    assert comp.json()["newly_failing_tests"] == ["test_pay"]

    # Existing execution_analysis report and TestExecution rows preserved
    with TestingSession() as db:
        assert db.get(AnalysisReport, legacy_ea_id) is not None
        assert len(list(db.execute(select(TestExecution)).scalars().all())) == 2


def test_execution_analytics_api_404_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session
    assert client.post("/api/v1/analyses/999999/execution-analytics").status_code == 404
    assert client.get("/api/v1/analyses/999999/execution-analytics").status_code == 404
    assert client.get("/api/v1/execution-analytics/999999").status_code == 404
    assert client.get("/api/v1/repositories/999999/execution-analytics").status_code == 404
    assert client.get("/api/v1/repositories/999999/flaky-tests").status_code == 404
    assert client.get("/api/v1/repositories/999999/regression-patterns").status_code == 404
    assert client.get("/api/v1/repositories/999999/test-reliability").status_code == 404
    assert client.get("/api/v1/repositories/999999/execution-trends").status_code == 404
    assert (
        client.post("/api/v1/repositories/999999/execution-analytics/compare", json={}).status_code
        == 404
    )
