"""API integration tests for Test Execution Engine foundation endpoints."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    GeneratedTestCodeRecord,
    Repository,
    TestExecution,
    TestResult,
    TestSuggestion,
)
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_exec_api.db"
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


def _seed_two_analyses(TestingSession: sessionmaker[Session]) -> tuple[int, int, int, int]:
    with TestingSession() as db:
        repo = Repository(name="exec-repo", source_type="zip")
        db.add(repo)
        db.flush()

        a1 = Analysis(repository_id=repo.id, status="completed")
        a2 = Analysis(repository_id=repo.id, status="completed")
        db.add_all([a1, a2])
        db.flush()

        db.add_all(
            [
                GeneratedTestCodeRecord(
                    analysis_id=a1.id,
                    code_identifier="code_ok",
                    test_case_id="tc_ok",
                    language="python",
                    framework="pytest",
                    file_name="test_ok.py",
                    source_code="def test_ok():\n    assert 1 + 1 == 2\n",
                    generation_status="generated",
                    generation_mode="deterministic_fallback",
                    human_review_required=False,
                ),
                GeneratedTestCodeRecord(
                    analysis_id=a1.id,
                    code_identifier="code_unsafe",
                    test_case_id="tc_unsafe",
                    language="python",
                    framework="pytest",
                    file_name="test_unsafe.py",
                    source_code="import subprocess\ndef test_u():\n    subprocess.run(['id'])\n",
                    generation_status="rejected_unsafe",
                    generation_mode="deterministic_fallback",
                    human_review_required=True,
                ),
                GeneratedTestCodeRecord(
                    analysis_id=a2.id,
                    code_identifier="code_other",
                    test_case_id="tc_other",
                    language="python",
                    framework="pytest",
                    file_name="test_other.py",
                    source_code="def test_other():\n    assert True\n",
                    generation_status="generated",
                    generation_mode="deterministic_fallback",
                    human_review_required=False,
                ),
            ]
        )

        legacy_exec = TestExecution(analysis_id=a1.id, execution_status="completed")
        manual_sug = TestSuggestion(
            analysis_id=a1.id,
            test_name="manual_test",
            test_type="UNIT",
            description="Manual suggestion",
            priority="HIGH",
            status="approved",
            source_agent="manual",
        )
        db.add_all([legacy_exec, manual_sug])
        db.commit()
        return a1.id, a2.id, legacy_exec.id, manual_sug.id


def test_execution_api_lifecycle_filters_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session
    a1_id, _, legacy_exec_id, manual_sug_id = _seed_two_analyses(TestingSession)

    # Missing approval -> 403
    no_approval = client.post(
        f"/api/v1/analyses/{a1_id}/test-executions",
        json={"generated_code_ids": ["code_ok"], "explicit_approval": False},
    )
    assert no_approval.status_code == 403

    # Unsafe code -> 400
    unsafe = client.post(
        f"/api/v1/analyses/{a1_id}/test-executions",
        json={
            "generated_code_ids": ["code_unsafe"],
            "explicit_approval": True,
            "approved_by": "qa",
            "review_acknowledged": True,
        },
    )
    assert unsafe.status_code == 400

    # Cross-analysis code -> 403
    cross = client.post(
        f"/api/v1/analyses/{a1_id}/test-executions",
        json={
            "generated_code_ids": ["code_other"],
            "explicit_approval": True,
            "approved_by": "qa",
        },
    )
    assert cross.status_code == 403

    # Valid creation -> 201 queued, execution_enabled=False
    created = client.post(
        f"/api/v1/analyses/{a1_id}/test-executions",
        json={
            "generated_code_ids": ["code_ok"],
            "explicit_approval": True,
            "approved_by": "qa-lead",
            "timeout_seconds": 30,
            "max_test_count": 10,
        },
    )
    assert created.status_code == 201, created.text
    created_json = created.json()
    exec_id = created_json["execution_id"]
    assert created_json["execution_status"] == "queued"
    assert created_json["execution_enabled"] is False
    assert created_json["approved_at"] is not None
    assert created_json["queued_at"] is not None

    # Duplicate active request -> 409
    dup = client.post(
        f"/api/v1/analyses/{a1_id}/test-executions",
        json={
            "generated_code_ids": ["code_ok"],
            "explicit_approval": True,
            "approved_by": "qa-lead",
        },
    )
    assert dup.status_code == 409

    # Get details & history
    detail = client.get(f"/api/v1/test-executions/{exec_id}")
    assert detail.status_code == 200
    assert detail.json()["execution_id"] == exec_id

    history = client.get(
        f"/api/v1/analyses/{a1_id}/test-executions",
        params={"status": "queued", "limit": 10, "offset": 0},
    )
    assert history.status_code == 200
    assert history.json()["total"] == 1

    # Results & logs
    with TestingSession() as db:
        db.add(TestResult(execution_id=exec_id, test_name="test_ok", status="queued"))
        db.commit()
    res = client.get(f"/api/v1/test-executions/{exec_id}/results")
    assert res.status_code == 200
    assert len(res.json()["results"]) == 1
    assert len(res.json()["logs"]) >= 3

    # Cancel queued execution -> 200
    cancelled = client.post(f"/api/v1/test-executions/{exec_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["execution_status"] == "cancelled"

    # Re-cancelling terminal execution -> 409
    assert client.post(f"/api/v1/test-executions/{exec_id}/cancel").status_code == 409

    # Existing legacy TestExecution & manual TestSuggestion intact
    with TestingSession() as db:
        assert db.get(TestExecution, legacy_exec_id) is not None
        assert db.get(TestSuggestion, manual_sug_id) is not None


def test_execution_api_404_and_422_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session

    assert (
        client.post(
            "/api/v1/analyses/999999/test-executions",
            json={
                "generated_code_ids": ["code_ok"],
                "explicit_approval": True,
                "approved_by": "qa",
            },
        ).status_code
        == 404
    )
    assert client.get("/api/v1/analyses/999999/test-executions").status_code == 404
    assert client.get("/api/v1/test-executions/999999").status_code == 404
    assert client.post("/api/v1/test-executions/999999/cancel").status_code == 404
    assert client.get("/api/v1/test-executions/999999/results").status_code == 404
