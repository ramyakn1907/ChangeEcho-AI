"""API integration tests for Evidence-Based Code Impact Analysis endpoints."""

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
from app.db.models import Analysis, AnalysisStatus, EvidenceRecord, ImpactFinding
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

    db_file = tmp_path / "test_impact_api.db"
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


def test_impact_analysis_full_pipeline_persistence_and_queries(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    v1 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int) -> int:\n    return x\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
        }
    )
    v2 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int, currency: str = 'USD') -> int:\n    return x\n",
            "app/order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
        }
    )

    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "imp-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "imp-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    analysis = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()
    analysis_id = analysis["analysis_id"]

    # Missing graph prerequisite returns 400
    pre_resp = client.post(f"/api/v1/analyses/{analysis_id}/analyze-impact")
    assert pre_resp.status_code == 400

    # Build graph first
    assert client.post(f"/api/v1/analyses/{analysis_id}/build-graph").status_code == 201

    # Run impact analysis
    imp_resp = client.post(f"/api/v1/analyses/{analysis_id}/analyze-impact")
    assert imp_resp.status_code == 201
    imp_data = imp_resp.json()
    assert imp_data["total_findings"] >= 2
    assert imp_data["statistics"]["total_impacted_components"] == imp_data["total_findings"]

    # Repeated analysis must not create duplicate findings or evidence
    imp_resp_2 = client.post(f"/api/v1/analyses/{analysis_id}/analyze-impact")
    assert imp_resp_2.status_code == 201
    assert imp_resp_2.json()["total_findings"] == imp_data["total_findings"]

    with TestingSession() as db:
        assert db.query(ImpactFinding).filter_by(analysis_id=analysis_id).count() == imp_data["total_findings"]
        assert db.query(EvidenceRecord).filter_by(analysis_id=analysis_id).count() >= imp_data["total_findings"]

    # Filtering & pagination
    list_resp = client.get(f"/api/v1/analyses/{analysis_id}/impact?impact_type=direct&limit=1&offset=0")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["findings"]) <= 1

    # Statistics endpoint
    stats_resp = client.get(f"/api/v1/analyses/{analysis_id}/impact/statistics")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["total_impacted_components"] == imp_data["total_findings"]

    # Finding detail, evidence, and path endpoints
    finding_id = imp_resp_2.json()["findings"][0]["id"]
    assert client.get(f"/api/v1/analyses/{analysis_id}/impact/{finding_id}").status_code == 200
    ev_resp = client.get(f"/api/v1/analyses/{analysis_id}/impact/{finding_id}/evidence")
    assert ev_resp.status_code == 200
    assert len(ev_resp.json()) >= 1
    path_resp = client.get(f"/api/v1/analyses/{analysis_id}/impact/{finding_id}/path")
    assert path_resp.status_code == 200
    assert len(path_resp.json()["path_nodes"]) >= 2


def test_missing_diff_prerequisite_and_404_handling(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    # Missing analysis
    assert client.post("/api/v1/analyses/999999/analyze-impact").status_code == 404
    assert client.get("/api/v1/analyses/999999/impact").status_code == 404
    assert client.get("/api/v1/analyses/999999/impact/statistics").status_code == 404

    # Analysis without completed diff
    repo = client.post(
        "/api/v1/repositories/",
        json={"name": "pending-repo", "source_type": "zip"},
    ).json()
    with TestingSession() as db:
        pending_analysis = Analysis(
            repository_id=repo["id"],
            status=AnalysisStatus.PENDING,
        )
        db.add(pending_analysis)
        db.commit()
        db.refresh(pending_analysis)
        aid = pending_analysis.id

    assert client.post(f"/api/v1/analyses/{aid}/analyze-impact").status_code == 400
    assert client.get(f"/api/v1/analyses/{aid}/impact/999999").status_code == 404
