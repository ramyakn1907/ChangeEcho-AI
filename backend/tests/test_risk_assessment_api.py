"""API integration tests for Risk Assessment Agent execution, retrieval, filters, and non-overwrite."""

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
from app.db.models import ImpactFinding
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

    db_file = tmp_path / "test_risk_agent_api.db"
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


def test_risk_assessment_agent_api_filters_pagination_and_score_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    assert any(a["agent_name"] == "risk_assessment" for a in client.get("/api/v1/agents").json())
    assert client.get("/api/v1/analyses/999999/risk-assessment").status_code == 404

    v1 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int) -> int:\n    return x\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
        }
    )
    v2 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int, fee: int = 1) -> int:\n    return x + fee\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
        }
    )

    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "ra-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "ra-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    aid = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()["analysis_id"]
    assert client.post(f"/api/v1/analyses/{aid}/build-graph").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-impact").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-risk").status_code == 200

    with TestingSession() as db:
        before_scores = {
            f.id: (f.risk_score, f.risk_level)
            for f in db.query(ImpactFinding).filter_by(analysis_id=aid).all()
        }

    # Not yet executed -> 404
    assert client.get(f"/api/v1/analyses/{aid}/risk-assessment").status_code == 404

    exec_resp = client.post(
        f"/api/v1/analyses/{aid}/agents/execute",
        json={
            "requests": [
                {
                    "agent_name": "risk_assessment",
                    "task_input": {"task_type": "risk_assessment"},
                }
            ]
        },
    )
    assert exec_resp.status_code == 200
    assert exec_resp.json()["overall_status"] == "success"

    # Existing deterministic risk scores must remain unchanged
    with TestingSession() as db:
        after_scores = {
            f.id: (f.risk_score, f.risk_level)
            for f in db.query(ImpactFinding).filter_by(analysis_id=aid).all()
        }
    assert before_scores == after_scores

    # Retrieval with pagination and filters
    get_resp = client.get(f"/api/v1/analyses/{aid}/risk-assessment?limit=1&offset=0")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["total_risk_items"] >= 1
    assert len(data["output"]["risk_items"]) <= 1

    filtered_resp = client.get(
        f"/api/v1/analyses/{aid}/risk-assessment?human_review_required=true"
    )
    assert filtered_resp.status_code == 200
    assert all(
        item["human_review_required"] is True
        for item in filtered_resp.json()["output"]["risk_items"]
    )
