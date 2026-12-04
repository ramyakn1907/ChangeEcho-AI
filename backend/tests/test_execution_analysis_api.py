"""API integration tests for Execution Results Analysis & Reporting endpoints."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    AnalysisReport,
    ChangedFile,
    ChangedSymbol,
    GeneratedTestCodeRecord,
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
    db_file = tmp_path / "test_exec_analysis_api.db"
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


def _seed_execution_with_failure(TestingSession: sessionmaker[Session]) -> tuple[int, int, int, str]:
    with TestingSession() as db:
        repo = Repository(name="rep-ea", source_type="zip")
        db.add(repo)
        db.flush()
        analysis = Analysis(repository_id=repo.id, status="completed")
        db.add(analysis)
        db.flush()

        cf = ChangedFile(
            analysis_id=analysis.id,
            file_path="app/billing.py",
            change_type="modified",
        )
        db.add(cf)
        db.flush()
        db.add(
            ChangedSymbol(
                changed_file_id=cf.id,
                symbol_name="calculate_total",
                qualified_name="calculate_total",
                symbol_type="function",
                symbol_change_type="modified",
                signature_changed=True,
            )
        )
        db.add(
            GeneratedTestCodeRecord(
                analysis_id=analysis.id,
                code_identifier="code_bill",
                test_case_id="tc_1",
                language="python",
                framework="pytest",
                file_name="test_billing.py",
                source_code="from billing import calculate_total\ndef test_calc():\n    assert calculate_total(10) == 10\n",
                generation_status="generated",
                generation_mode="deterministic_fallback",
                human_review_required=False,
            )
        )
        raw_stdout = "FAILED tests/test_billing.py::test_calc - AssertionError: 11 != 10\n1 failed in 0.02s\n"
        ex = TestExecution(
            analysis_id=analysis.id,
            execution_status="completed",
            exit_code=1,
            stdout=raw_stdout,
            stderr="",
            selected_code_ids_json=["code_bill"],
            execution_summary_json={"total_tests": 1, "failed": 1},
        )
        db.add(ex)
        db.flush()
        db.add(
            TestResult(
                execution_id=ex.id,
                test_name="test_calc",
                status="failed",
                error_message="AssertionError: 11 != 10",
                code_identifier="code_bill",
            )
        )
        legacy_report = AnalysisReport(
            analysis_id=analysis.id,
            report_type="analysis",
            summary="Existing analysis report",
            risk_score=10.0,
            report_json={"legacy": True},
        )
        db.add(legacy_report)
        db.commit()
        return analysis.id, ex.id, legacy_report.id, raw_stdout


def test_execution_analysis_api_end_to_end_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session
    aid, eid, legacy_rep_id, raw_stdout = _seed_execution_with_failure(TestingSession)

    # 404 before analysis exists
    assert client.get(f"/api/v1/test-executions/{eid}/analysis").status_code == 404
    assert client.post("/api/v1/test-executions/999999/analyze").status_code == 404

    # Trigger analysis
    created = client.post(f"/api/v1/test-executions/{eid}/analyze")
    assert created.status_code == 201, created.text
    rep = created.json()
    report_id = rep["report_id"]
    assert rep["analysis_id"] == aid
    assert rep["execution_id"] == eid
    assert rep["output"]["quality_summary"]["failed"] == 1
    assert rep["output"]["failure_analyses"][0]["failure_category"] == "ASSERTION_FAILURE"
    assert "app/billing.py" in rep["output"]["failure_analyses"][0]["related_files"]
    assert rep["output"]["root_cause_hypotheses"][0]["confirmed_root_cause"] is False

    # Latest for execution
    latest = client.get(f"/api/v1/test-executions/{eid}/analysis")
    assert latest.status_code == 200
    assert latest.json()["report_id"] == report_id

    # List paginated for analysis
    listed = client.get(f"/api/v1/analyses/{aid}/execution-reports", params={"limit": 10, "offset": 0})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    # Complete report, failures, and recommendations endpoints
    assert client.get(f"/api/v1/execution-reports/{report_id}").status_code == 200
    failures = client.get(f"/api/v1/execution-reports/{report_id}/failures")
    assert failures.status_code == 200
    assert len(failures.json()) == 1
    recs = client.get(f"/api/v1/execution-reports/{report_id}/recommendations")
    assert recs.status_code == 200
    assert len(recs.json()) >= 1

    # Verify raw execution logs untouched and legacy AnalysisReport preserved
    with TestingSession() as db:
        ex_row = db.get(TestExecution, eid)
        assert ex_row is not None
        assert ex_row.stdout == raw_stdout
        assert db.get(AnalysisReport, legacy_rep_id) is not None
        assert db.get(AnalysisReport, legacy_rep_id).report_type == "analysis"


def test_execution_analysis_api_404_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session
    assert client.get("/api/v1/test-executions/999999/analysis").status_code == 404
    assert client.get("/api/v1/analyses/999999/execution-reports").status_code == 404
    assert client.get("/api/v1/execution-reports/999999").status_code == 404
    assert client.get("/api/v1/execution-reports/999999/failures").status_code == 404
    assert client.get("/api/v1/execution-reports/999999/recommendations").status_code == 404
