"""API integration tests for Code Dependency Graph endpoints."""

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
from app.db.models import Analysis, AnalysisStatus, GraphEdge, GraphNode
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

    db_file = tmp_path / "test_graph_api.db"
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


def test_build_persist_rebuild_and_query_graph_endpoints(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    v1 = _zip_bytes(
        {
            "app/mod_a.py": "def fn_a():\n    return 1\n",
            "app/mod_b.py": "from mod_a import fn_a\ndef fn_b():\n    return fn_a()\n",
        }
    )
    v2 = _zip_bytes(
        {
            "app/mod_a.py": "import mod_b\ndef fn_a():\n    return 2\n",
            "app/mod_b.py": "from mod_a import fn_a\ndef fn_b():\n    return fn_a()\n",
        }
    )

    repo1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "graph-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    repo2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "graph-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    analysis = client.post(
        f"/api/v1/repositories/{repo2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": repo1["repository_id"]},
    ).json()
    analysis_id = analysis["analysis_id"]

    # Build graph
    build_resp = client.post(f"/api/v1/analyses/{analysis_id}/build-graph")
    assert build_resp.status_code == 201
    built = build_resp.json()
    assert built["analysis_id"] == analysis_id
    assert built["total_nodes"] > 0
    assert built["total_edges"] > 0
    assert built["statistics"]["circular_dependency_count"] == 1

    # Rebuild graph must not create duplicate DB rows
    rebuild_resp = client.post(f"/api/v1/analyses/{analysis_id}/build-graph")
    assert rebuild_resp.status_code == 201
    assert rebuild_resp.json()["total_nodes"] == built["total_nodes"]
    assert rebuild_resp.json()["total_edges"] == built["total_edges"]

    with TestingSession() as db:
        assert db.query(GraphNode).filter_by(analysis_id=analysis_id).count() == built["total_nodes"]
        assert db.query(GraphEdge).filter_by(analysis_id=analysis_id).count() == built["total_edges"]

    # GET graph with filtering & pagination
    get_resp = client.get(f"/api/v1/analyses/{analysis_id}/graph?node_type=Function&limit=10")
    assert get_resp.status_code == 200
    assert get_resp.json()["total_nodes"] == 2

    # GET statistics
    stats_resp = client.get(f"/api/v1/analyses/{analysis_id}/graph/statistics")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["functions"] == 2
    assert stats_resp.json()["circular_dependency_count"] == 1

    # GET cycles
    cycles_resp = client.get(f"/api/v1/analyses/{analysis_id}/graph/cycles")
    assert cycles_resp.status_code == 200
    assert len(cycles_resp.json()) == 1

    # GET node details, dependencies, and dependents
    node_resp = client.get(f"/api/v1/analyses/{analysis_id}/graph/nodes/module:mod_a")
    assert node_resp.status_code == 200
    assert node_resp.json()["node_type"] == "Module"

    deps_resp = client.get(
        f"/api/v1/analyses/{analysis_id}/graph/nodes/module:mod_a/dependencies?relationship_type=IMPORTS"
    )
    assert deps_resp.status_code == 200
    assert deps_resp.json()["total"] == 1
    assert deps_resp.json()["nodes"][0]["node_id"] == "module:mod_b"

    dependents_resp = client.get(
        f"/api/v1/analyses/{analysis_id}/graph/nodes/module:mod_b/dependents?transitive=true&depth=2&relationship_type=IMPORTS"
    )
    assert dependents_resp.status_code == 200
    assert dependents_resp.json()["total"] >= 1


def test_missing_analysis_and_missing_node_return_404(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session

    assert client.post("/api/v1/analyses/999999/build-graph").status_code == 404
    assert client.get("/api/v1/analyses/999999/graph").status_code == 404
    assert client.get("/api/v1/analyses/999999/graph/statistics").status_code == 404
    assert client.get("/api/v1/analyses/999999/graph/cycles").status_code == 404
