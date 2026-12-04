"""API integration tests for Test Prioritization & Regression Selection endpoints."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    AnalysisReport,
    ChangedFile,
    Repository,
    TestExecution,
    TestSuggestion,
)
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_prio_api.db"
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
        repo = Repository(name="prio-repo", source_type="zip")
        db.add(repo)
        db.flush()
        analysis = Analysis(repository_id=repo.id, status="completed")
        db.add(analysis)
        db.flush()
        db.add(ChangedFile(analysis_id=analysis.id, file_path="app/pay.py", change_type="modified"))
        disc_report = AnalysisReport(
            analysis_id=analysis.id,
            report_type="test_discovery",
            analysis_mode="deterministic_fallback",
            summary="Discovered 2 tests",
            report_json={
                "executive_summary": "Discovered 2 tests",
                "discovered_tests": [
                    {
                        "test_identifier": "tests/test_pay.py::test_charge",
                        "test_file_path": "tests/test_pay.py",
                        "function_or_class_name": "test_charge",
                        "framework": "pytest",
                        "language": "python",
                        "discovery_method": "AST_DISCOVERY",
                        "related_source_files": ["app/pay.py"],
                        "related_source_symbols": [],
                        "evidence_references": ["ast:tests/test_pay.py:test_charge"],
                    },
                    {
                        "test_identifier": "tests/test_other.py::test_other",
                        "test_file_path": "tests/test_other.py",
                        "function_or_class_name": "test_other",
                        "framework": "pytest",
                        "language": "python",
                        "discovery_method": "AST_DISCOVERY",
                        "related_source_files": [],
                        "related_source_symbols": [],
                        "evidence_references": [],
                    },
                ],
                "mappings": [
                    {
                        "mapping_id": "m1",
                        "test_identifier": "tests/test_pay.py::test_charge",
                        "test_file_path": "tests/test_pay.py",
                        "source_file": "app/pay.py",
                        "mapping_method": "DIRECT_IMPORT",
                        "confidence_score": 90.0,
                    },
                    {
                        "mapping_id": "m2",
                        "test_identifier": "tests/test_other.py::test_other",
                        "test_file_path": "tests/test_other.py",
                        "mapping_method": "UNKNOWN",
                        "confidence_score": 0.0,
                    },
                ],
            },
        )
        man_sug = TestSuggestion(
            analysis_id=analysis.id,
            test_name="manual_smoke",
            test_type="UNIT",
            description="Manual",
            priority="HIGH",
            status="approved",
            source_agent="manual",
            metadata_json={"related_files": ["app/pay.py"]},
        )
        ex = TestExecution(analysis_id=analysis.id, execution_status="completed")
        db.add_all([disc_report, man_sug, ex])
        db.commit()
        return analysis.id, disc_report.id, man_sug.id, ex.id


def test_prioritization_api_end_to_end_filters_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session
    aid, disc_id, man_id, ex_id = _seed(TestingSession)

    created = client.post(
        f"/api/v1/analyses/{aid}/prioritize-tests",
        json={"selection_mode": "TARGETED", "constraints": {"include_manual": False}},
    )
    assert created.status_code == 201, created.text
    plan_id = created.json()["plan_id"]
    assert created.json()["summary"]["total_selected_tests"] == 1
    assert created.json()["summary"]["estimated_execution_duration_seconds"] is None

    # Filtered prioritized tests
    pt = client.get(
        f"/api/v1/analyses/{aid}/prioritized-tests",
        params={"category": "LOW", "framework": "pytest"},
    )
    assert pt.status_code == 200
    assert pt.json()["filtered"] == 1

    plans = client.get(f"/api/v1/analyses/{aid}/regression-plans")
    assert plans.status_code == 200
    assert plans.json()["total"] == 1

    assert client.get(f"/api/v1/regression-plans/{plan_id}").status_code == 200
    sel = client.get(f"/api/v1/regression-plans/{plan_id}/selected-tests")
    assert sel.status_code == 200
    assert sel.json()["total"] == 1
    exc = client.get(f"/api/v1/regression-plans/{plan_id}/excluded-tests")
    assert exc.status_code == 200
    assert exc.json()["total"] >= 1

    # Verify discovery report, manual suggestion, and execution records preserved
    with TestingSession() as db:
        assert db.get(AnalysisReport, disc_id) is not None
        assert db.get(TestSuggestion, man_id) is not None
        assert db.get(TestExecution, ex_id) is not None


def test_prioritization_api_404_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session
    assert client.post("/api/v1/analyses/999999/prioritize-tests").status_code == 404
    assert client.get("/api/v1/analyses/999999/prioritized-tests").status_code == 404
    assert client.get("/api/v1/analyses/999999/regression-plans").status_code == 404
    assert client.get("/api/v1/regression-plans/999999").status_code == 404
    assert client.get("/api/v1/regression-plans/999999/selected-tests").status_code == 404
    assert client.get("/api/v1/regression-plans/999999/excluded-tests").status_code == 404
