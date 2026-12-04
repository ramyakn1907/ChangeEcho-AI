"""API integration tests for Change Understanding Agent execution and retrieval."""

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
from app.db.session import Base, get_db
from app.main import app


def _zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    ws_root = tmp_path / "zip_ws"
    ws_root.mkdir()
    monkeypatch.setenv("ZIP_INGESTION_WORKSPACE_DIR", str(ws_root))
    get_settings.cache_clear()

    db_file = tmp_path / "test_cu_api.db"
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
            yield test_client
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_execute_and_retrieve_change_understanding_and_404_cases(client: TestClient) -> None:
    # Registered in default registry
    agents_resp = client.get("/api/v1/agents")
    assert agents_resp.status_code == 200
    assert any(a["agent_name"] == "change_understanding" for a in agents_resp.json())

    # Missing analysis -> 404
    assert client.get("/api/v1/analyses/999999/change-understanding").status_code == 404

    v1 = _zip_bytes({"app/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"})
    v2 = _zip_bytes(
        {
            "app/calc.py": (
                "def add(a: int, b: int, c: int = 0) -> int:\n"
                "    return a + b + c\n"
            )
        }
    )
    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "cu-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "cu-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    aid = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()["analysis_id"]

    # No successful result yet -> 404
    assert client.get(f"/api/v1/analyses/{aid}/change-understanding").status_code == 404

    # Execute via standard /agents/execute endpoint
    exec_resp = client.post(
        f"/api/v1/analyses/{aid}/agents/execute",
        json={
            "requests": [
                {
                    "agent_name": "change_understanding",
                    "task_input": {
                        "task_type": "change_understanding",
                        "parameters": {"analysis_depth": "standard", "include_evidence": True},
                    },
                }
            ]
        },
    )
    assert exec_resp.status_code == 200
    assert exec_resp.json()["overall_status"] == "success"

    # Retrieve with pagination
    get_resp = client.get(f"/api/v1/analyses/{aid}/change-understanding?limit=1&offset=0")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["analysis_id"] == aid
    assert data["agent_name"] == "change_understanding"
    assert data["total_file_explanations"] == 1
    assert data["total_symbol_explanations"] == 1
    assert data["output"]["classification"] == "API_CHANGE"
    assert len(data["output"]["evidence_references"]) >= 2
