"""API integration tests for the Analysis Orchestration Engine."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Analysis, AnalysisStatus
from app.db.session import Base, get_db
from app.main import app
from app.services import orchestration_service


def _zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    ws_root = tmp_path / "zip_ws"
    ws_root.mkdir()
    monkeypatch.setenv("ZIP_INGESTION_WORKSPACE_DIR", str(ws_root))
    get_settings.cache_clear()

    db_file = tmp_path / "test_orchestration_api.db"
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


def test_orchestration_run_status_complete_and_retry_eligibility(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session

    v1 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int) -> int:\n    return x\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
        }
    )
    v2 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int, fee: int = 2) -> int:\n    return x + fee\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
        }
    )

    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "orch-api-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "orch-api-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    run_resp = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/run-analysis",
        json={"baseline_repository_id": r1["repository_id"]},
    )
    assert run_resp.status_code == 202
    aid = run_resp.json()["analysis_id"]

    status_resp = client.get(f"/api/v1/analyses/{aid}/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["status"] == AnalysisStatus.COMPLETED.value
    assert status_data["progress_percentage"] == 100.0
    assert len(status_data["completed_stages"]) == 7

    complete_resp = client.get(f"/api/v1/analyses/{aid}/complete?limit=10&offset=0")
    assert complete_resp.status_code == 200
    complete_data = complete_resp.json()
    assert complete_data["status"] == AnalysisStatus.COMPLETED.value
    assert complete_data["change_statistics"]["modified_files"] == 1
    assert complete_data["graph_statistics"]["total_nodes"] > 0
    assert complete_data["total_impact_findings"] >= 2
    assert complete_data["report"] is not None

    # Retrying a completed analysis must be rejected with 400
    retry_completed = client.post(f"/api/v1/analyses/{aid}/retry")
    assert retry_completed.status_code == 400


def test_orchestration_missing_prerequisites_duplicate_protection_and_retry(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    # Nonexistent repository
    assert client.post("/api/v1/repositories/999999/run-analysis", json={}).status_code == 404
    assert client.get("/api/v1/analyses/999999/status").status_code == 404
    assert client.get("/api/v1/analyses/999999/complete").status_code == 404
    assert client.post("/api/v1/analyses/999999/retry").status_code == 404

    # ZIP repository without snapshot fails readiness validation
    empty_zip_repo = client.post(
        "/api/v1/repositories/",
        json={"name": "un-ingested-zip", "source_type": "zip"},
    ).json()
    run_resp = client.post(
        f"/api/v1/repositories/{empty_zip_repo['id']}/run-analysis",
        json={},
    )
    assert run_resp.status_code == 202
    aid = run_resp.json()["analysis_id"]
    st = client.get(f"/api/v1/analyses/{aid}/status").json()
    assert st["status"] == AnalysisStatus.FAILED.value
    assert "validate_readiness" in st["failed_stages"]

    # Duplicate execution protection when an analysis is RUNNING
    with TestingSession() as db:
        running = Analysis(
            repository_id=empty_zip_repo["id"],
            status=AnalysisStatus.RUNNING,
            pipeline_state_json=orchestration_service.create_initial_pipeline_state(),
        )
        db.add(running)
        db.commit()
        db.refresh(running)
        running_id = running.id

    assert (
        client.post(f"/api/v1/repositories/{empty_zip_repo['id']}/run-analysis", json={}).status_code
        == 409
    )
    assert client.post(f"/api/v1/analyses/{running_id}/retry").status_code == 409

    # Retry on failed analysis increments retry_count
    retry_resp = client.post(f"/api/v1/analyses/{aid}/retry")
    assert retry_resp.status_code == 202
    assert retry_resp.json()["retry_count"] == 1
