"""API integration tests for Dependency & Impact Reasoning Agent execution and retrieval."""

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

    db_file = tmp_path / "test_dep_impact_api.db"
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


def test_execute_and_retrieve_dependency_impact_with_pagination_and_404(client: TestClient) -> None:
    agents_resp = client.get("/api/v1/agents")
    assert agents_resp.status_code == 200
    assert any(a["agent_name"] == "dependency_impact" for a in agents_resp.json())

    assert client.get("/api/v1/analyses/999999/dependency-impact").status_code == 404

    v1 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int) -> int:\n    return x\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
            "app/api.py": "from order import place\n\ndef submit(x: int) -> int:\n    return place(x)\n",
        }
    )
    v2 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int, fee: int = 1) -> int:\n    return x + fee\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
            "app/api.py": "from order import place\n\ndef submit(x: int) -> int:\n    return place(x)\n",
        }
    )

    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "di-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "di-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    aid = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()["analysis_id"]
    assert client.post(f"/api/v1/analyses/{aid}/build-graph").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-impact").status_code == 201

    # No dependency_impact execution yet -> 404
    assert client.get(f"/api/v1/analyses/{aid}/dependency-impact").status_code == 404

    # Sequential execution of change_understanding followed by dependency_impact
    exec_resp = client.post(
        f"/api/v1/analyses/{aid}/agents/execute",
        json={
            "requests": [
                {
                    "agent_name": "change_understanding",
                    "task_input": {"task_type": "change_understanding"},
                },
                {
                    "agent_name": "dependency_impact",
                    "task_input": {
                        "task_type": "blast_radius_analysis",
                        "parameters": {"traversal_depth": 3},
                    },
                    "depends_on": ["change_understanding"],
                },
            ]
        },
    )
    assert exec_resp.status_code == 200
    assert exec_resp.json()["overall_status"] == "success"
    assert exec_resp.json()["succeeded"] == 2

    # Retrieve with pagination
    get_resp = client.get(f"/api/v1/analyses/{aid}/dependency-impact?limit=1&offset=0")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["analysis_id"] == aid
    assert data["agent_name"] == "dependency_impact"
    assert data["total_direct_dependents"] >= 1
    assert data["total_dependency_paths"] >= 1
    assert len(data["output"]["direct_dependents"]) <= 1
    assert len(data["output"]["dependency_paths"]) <= 1
