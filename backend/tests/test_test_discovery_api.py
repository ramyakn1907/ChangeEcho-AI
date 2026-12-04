"""API integration tests for Test Discovery & Coverage Gap Detection endpoints."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import AnalysisReport, TestExecution, TestSuggestion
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
) -> Generator[tuple[TestClient, sessionmaker[Session], Path], None, None]:
    ws_root = tmp_path / "zip_ws"
    ws_root.mkdir()
    monkeypatch.setenv("ZIP_INGESTION_WORKSPACE_DIR", str(ws_root))
    monkeypatch.setenv("INGESTION_WORKSPACE_DIR", str(ws_root))
    get_settings.cache_clear()

    db_file = tmp_path / "test_discovery_api.db"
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
            yield test_client, TestingSession, ws_root
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_test_discovery_api_idempotency_filters_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session], Path],
) -> None:
    client, TestingSession, ws_root = client_and_session

    v1 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int) -> int:\n    return x\n",
            "app/refund.py": "def refund(x: int) -> int:\n    return x\n",
        }
    )
    v2 = _zip_bytes(
        {
            "app/pay.py": "def charge(x: int, fee: int = 1) -> int:\n    return x + fee\n",
            "app/refund.py": "def refund(x: int) -> int:\n    return x - 1\n",
            "tests/test_pay.py": "from pay import charge\n\ndef test_charge():\n    assert charge(10) == 11\n",
            "frontend/ui.test.js": "test('renders', () => {});\n",
        }
    )

    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "disc-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "disc-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    aid = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()["analysis_id"]

    # Seed manual & generated TestSuggestion and TestExecution to verify preservation
    with TestingSession() as db:
        man_sug = TestSuggestion(
            analysis_id=aid,
            test_name="manual_sug",
            test_type="UNIT",
            description="Manual",
            priority="HIGH",
            status="approved",
            source_agent="manual",
        )
        gen_sug = TestSuggestion(
            analysis_id=aid,
            test_name="gen_sug",
            test_type="UNIT",
            description="Generated",
            priority="MEDIUM",
            status="validated",
            source_agent="test_case_generation",
        )
        ex = TestExecution(analysis_id=aid, execution_status="completed")
        db.add_all([man_sug, gen_sug, ex])
        db.commit()
        man_id, gen_id, ex_id = man_sug.id, gen_sug.id, ex.id

    repo_ws = ws_root / "repo_snapshot"
    (repo_ws / "tests").mkdir(parents=True)
    (repo_ws / "frontend").mkdir(parents=True)
    (repo_ws / "tests" / "test_pay.py").write_text(
        "from pay import charge\n\ndef test_charge():\n    assert charge(10) == 11\n",
        encoding="utf-8",
    )
    (repo_ws / "frontend" / "ui.test.js").write_text(
        "test('renders', () => {});\n",
        encoding="utf-8",
    )
    # Trigger discovery
    resp1 = client.post(
        f"/api/v1/analyses/{aid}/discover-tests",
        params={"workspace_path": str(repo_ws)},
    )
    assert resp1.status_code == 201, resp1.text
    d1 = resp1.json()
    assert d1["summary"]["total_discovered_tests"] == 2
    assert d1["summary"]["measured_coverage_available"] is False

    # Re-run idempotently
    resp2 = client.post(
        f"/api/v1/analyses/{aid}/discover-tests",
        params={"workspace_path": str(repo_ws)},
    )
    assert resp2.status_code == 201

    with TestingSession() as db:
        reports = list(
            db.execute(
                select(AnalysisReport).where(
                    AnalysisReport.analysis_id == aid,
                    AnalysisReport.report_type == "test_discovery",
                )
            )
            .scalars()
            .all()
        )
        assert len(reports) == 1
        assert db.get(TestSuggestion, man_id) is not None
        assert db.get(TestSuggestion, gen_id) is not None
        assert db.get(TestExecution, ex_id) is not None

    # Retrieval, filtering & pagination
    tests_py = client.get(
        f"/api/v1/analyses/{aid}/discovered-tests",
        params={"framework": "pytest", "limit": 10, "offset": 0},
    )
    assert tests_py.status_code == 200
    assert tests_py.json()["filtered"] == 1

    mappings = client.get(f"/api/v1/analyses/{aid}/test-mappings")
    assert mappings.status_code == 200
    assert mappings.json()["total"] >= 2

    gaps = client.get(
        f"/api/v1/analyses/{aid}/coverage-gaps",
        params={"category": "NO_TEST_FOUND"},
    )
    assert gaps.status_code == 200
    assert gaps.json()["filtered"] >= 1

    summary = client.get(f"/api/v1/analyses/{aid}/test-discovery-summary")
    assert summary.status_code == 200
    assert summary.json()["total_discovered_tests"] == 2


def test_test_discovery_api_404_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session], Path],
) -> None:
    client, _, _ = client_and_session
    assert client.post("/api/v1/analyses/999999/discover-tests").status_code == 404
    assert client.get("/api/v1/analyses/999999/discovered-tests").status_code == 404
    assert client.get("/api/v1/analyses/999999/test-mappings").status_code == 404
    assert client.get("/api/v1/analyses/999999/coverage-gaps").status_code == 404
    assert client.get("/api/v1/analyses/999999/test-discovery-summary").status_code == 404
