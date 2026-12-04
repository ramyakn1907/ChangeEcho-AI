"""API integration tests for Evidence Quality Assessment and Risk Analysis endpoints."""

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

    db_file = tmp_path / "test_risk_api.db"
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


def test_evidence_and_risk_api_full_workflow_and_idempotency(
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
            "app/pay.py": "def charge(x: int, tax: float = 0.1) -> float:\n    return x * (1 + tax)\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> float:\n    return charge(x)\n",
        }
    )

    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "risk-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "risk-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    analysis_id = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()["analysis_id"]
    assert client.post(f"/api/v1/analyses/{analysis_id}/build-graph").status_code == 201
    assert client.post(f"/api/v1/analyses/{analysis_id}/analyze-impact").status_code == 201

    # Assess evidence
    ev_resp = client.post(f"/api/v1/analyses/{analysis_id}/assess-evidence")
    assert ev_resp.status_code == 200
    ev_data = ev_resp.json()
    assert ev_data["total_findings"] >= 2
    assert ev_data["average_confidence_score"] > 0

    # Get evidence quality with filter & pagination
    eq_resp = client.get(f"/api/v1/analyses/{analysis_id}/evidence-quality?min_confidence=0&limit=1")
    assert eq_resp.status_code == 200
    assert len(eq_resp.json()["assessments"]) == 1

    # Get evidence issues
    issues_resp = client.get(f"/api/v1/analyses/{analysis_id}/evidence-issues")
    assert issues_resp.status_code == 200

    # Analyze risk (idempotent on repeated call)
    risk_resp_1 = client.post(f"/api/v1/analyses/{analysis_id}/analyze-risk")
    assert risk_resp_1.status_code == 200
    risk_data_1 = risk_resp_1.json()
    assert risk_data_1["total_findings"] == ev_data["total_findings"]
    assert len(risk_data_1["recommended_actions"]) >= 1

    risk_resp_2 = client.post(f"/api/v1/analyses/{analysis_id}/analyze-risk")
    assert risk_resp_2.status_code == 200
    assert risk_resp_2.json()["total_findings"] == risk_data_1["total_findings"]

    # Get persisted risk report, statistics, and single finding risk
    get_risk = client.get(f"/api/v1/analyses/{analysis_id}/risk?limit=1&offset=0")
    assert get_risk.status_code == 200
    assert len(get_risk.json()["findings"]) == 1

    stats_resp = client.get(f"/api/v1/analyses/{analysis_id}/risk/statistics")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["total_findings"] == risk_data_1["total_findings"]

    fid = risk_data_1["findings"][0]["finding_id"]
    single_resp = client.get(f"/api/v1/analyses/{analysis_id}/risk/{fid}")
    assert single_resp.status_code == 200
    assert single_resp.json()["finding_id"] == fid


def test_missing_analysis_and_missing_finding_return_404(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    assert client.post("/api/v1/analyses/999999/assess-evidence").status_code == 404
    assert client.get("/api/v1/analyses/999999/evidence-quality").status_code == 404
    assert client.post("/api/v1/analyses/999999/analyze-risk").status_code == 404
    assert client.get("/api/v1/analyses/999999/risk").status_code == 404
    assert client.get("/api/v1/analyses/999999/risk/statistics").status_code == 404

    repo = client.post(
        "/api/v1/repositories/",
        json={"name": "no-impact-repo", "source_type": "zip"},
    ).json()
    with TestingSession() as db:
        a = Analysis(repository_id=repo["id"], status=AnalysisStatus.PENDING)
        db.add(a)
        db.commit()
        db.refresh(a)
        aid = a.id

    assert client.post(f"/api/v1/analyses/{aid}/assess-evidence").status_code == 400
    assert client.post(f"/api/v1/analyses/{aid}/analyze-risk").status_code == 400
    assert client.get(f"/api/v1/analyses/{aid}/risk/999999").status_code == 404
