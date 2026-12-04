"""API integration tests for Test Execution Orchestration endpoints."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import (
    Analysis,
    AnalysisReport,
    GeneratedTestCodeRecord,
    Repository,
    TestExecution,
)
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    monkeypatch.setenv("SANDBOX_ENABLED", "false")
    get_settings.cache_clear()

    db_file = tmp_path / "test_orch_api.db"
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
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed(TestingSession: sessionmaker[Session]) -> tuple[int, int, int]:
    with TestingSession() as db:
        repo = Repository(name="api-orch", source_type="zip")
        db.add(repo)
        db.flush()
        analysis = Analysis(repository_id=repo.id, status="completed")
        db.add(analysis)
        db.flush()
        db.add(
            GeneratedTestCodeRecord(
                analysis_id=analysis.id,
                code_identifier="c1",
                test_case_id="tc1",
                language="python",
                framework="pytest",
                file_name="test_1.py",
                source_code="def test_1():\n    assert True\n",
                generation_status="generated",
                generation_mode="deterministic_fallback",
                human_review_required=False,
            )
        )
        plan = AnalysisReport(
            analysis_id=analysis.id,
            report_type="regression_plan",
            analysis_mode="deterministic_fallback",
            summary="Plan",
            report_json={
                "executive_summary": "Plan",
                "selection_mode": "TARGETED",
                "constraints": {},
                "summary": {"selection_mode": "TARGETED"},
                "selected_tests": [
                    {"test_identifier": "generated:tc1", "test_name": "T1", "test_source": "generated", "priority_score": 80.0, "priority_category": "HIGH"}
                ],
                "excluded_tests": [],
            },
        )
        legacy_exec = TestExecution(analysis_id=analysis.id, execution_status="completed")
        db.add_all([plan, legacy_exec])
        db.commit()
        return analysis.id, plan.id, legacy_exec.id


def test_orchestration_api_lifecycle_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session
    aid, plan_id, legacy_exec_id = _seed(TestingSession)

    created = client.post(
        f"/api/v1/regression-plans/{plan_id}/orchestrate",
        json={
            "execution_mode": "SEQUENTIAL",
            "test_approvals": [
                {
                    "test_identifier": "generated:tc1",
                    "code_identifier": "c1",
                    "explicit_approval": True,
                    "approved_by": "qa-lead",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    oid = created.json()["orchestration_id"]
    assert created.json()["progress"]["approved_tests"] == 1

    # Start when SANDBOX_ENABLED=false -> 503
    assert client.post(f"/api/v1/orchestrations/{oid}/start").status_code == 503

    # Detail, status, batches, history
    assert client.get(f"/api/v1/orchestrations/{oid}").status_code == 200
    assert client.get(f"/api/v1/orchestrations/{oid}/status").status_code == 200
    batches = client.get(f"/api/v1/orchestrations/{oid}/batches")
    assert batches.status_code == 200
    assert batches.json()["total"] == 1

    hist = client.get(f"/api/v1/analyses/{aid}/orchestrations")
    assert hist.status_code == 200
    assert hist.json()["total"] == 1

    # Retry when policy is NONE -> 409
    assert client.post(f"/api/v1/orchestrations/{oid}/retry-failed").status_code == 409

    # Cancel -> 200
    can = client.post(f"/api/v1/orchestrations/{oid}/cancel")
    assert can.status_code == 200
    assert can.json()["status"] == "CANCELLED"

    # Legacy TestExecution preserved
    with TestingSession() as db:
        assert db.get(TestExecution, legacy_exec_id) is not None


def test_orchestration_api_404_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session
    assert client.post("/api/v1/regression-plans/999999/orchestrate", json={}).status_code == 404
    assert client.post("/api/v1/orchestrations/999999/start").status_code in (404, 503)
    assert client.get("/api/v1/orchestrations/999999").status_code == 404
    assert client.get("/api/v1/orchestrations/999999/status").status_code == 404
    assert client.get("/api/v1/orchestrations/999999/batches").status_code == 404
    assert client.post("/api/v1/orchestrations/999999/cancel").status_code == 404
    assert client.post("/api/v1/orchestrations/999999/retry-failed").status_code == 404
    assert client.get("/api/v1/analyses/999999/orchestrations").status_code == 404
