"""End-to-end backend integration tests for all frontend-consumed API contracts."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import Base, get_db
from app.main import app


def _make_zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


@pytest.fixture()
def client_and_session(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "test_integration.db"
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


def test_cors_and_health_endpoints(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = client_and_session
    monkeypatch.setenv("SANDBOX_ENABLED", "false")
    get_settings.cache_clear()

    # Wildcard origins are stripped when allow_credentials=True
    settings = Settings(CORS_ORIGINS="*,http://localhost:5173")
    assert settings.CORS_ORIGINS == ["http://localhost:5173"]

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    sandbox = client.get("/api/v1/health/sandbox")
    assert sandbox.status_code == 200
    assert "ready" in sandbox.json()
    assert "docker_available" in sandbox.json()

    preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_full_zip_analysis_graph_impact_risk_test_and_analytics_workflow(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session

    # 1. Create GitHub repo metadata record & list repositories
    gh_resp = client.post(
        "/api/v1/repositories/",
        json={
            "name": "sample-gh",
            "source_type": "github",
            "repository_url": "https://github.com/acme/sample-gh",
            "default_branch": "main",
        },
    )
    assert gh_resp.status_code == 201
    list_resp = client.get("/api/v1/repositories/")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1

    # 2. Upload baseline and target ZIP repositories
    base_zip = _make_zip_bytes(
        {
            "app/__init__.py": "",
            "app/pricing.py": "def calculate_total(price: float) -> float:\n    return price\n",
            "app/checkout.py": "from app.pricing import calculate_total\n\ndef checkout(p: float) -> float:\n    return calculate_total(p)\n",
            "tests/test_pricing.py": "from app.pricing import calculate_total\n\ndef test_calc():\n    assert calculate_total(10) == 10\n",
        }
    )
    target_zip = _make_zip_bytes(
        {
            "app/__init__.py": "",
            "app/pricing.py": "def calculate_total(price: float, tax: float = 0.1) -> float:\n    return price * (1 + tax)\n",
            "app/checkout.py": "from app.pricing import calculate_total\n\ndef checkout(p: float) -> float:\n    return calculate_total(p)\n",
            "tests/test_pricing.py": "from app.pricing import calculate_total\n\ndef test_calc():\n    assert calculate_total(10) == 11\n",
        }
    )

    base_upload = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "billing-base"},
        files={"file": ("base.zip", base_zip, "application/zip")},
    )
    assert base_upload.status_code == 201
    base_repo_id = base_upload.json()["repository_id"]

    target_upload = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "billing-target"},
        files={"file": ("target.zip", target_zip, "application/zip")},
    )
    assert target_upload.status_code == 201
    target_repo_id = target_upload.json()["repository_id"]

    # 3. Run change analysis
    analyze_resp = client.post(
        f"/api/v1/repositories/{target_repo_id}/analyze-changes",
        json={"baseline_repository_id": base_repo_id, "include_unchanged": False},
    )
    assert analyze_resp.status_code == 201
    analysis_id = analyze_resp.json()["analysis_id"]
    assert analyze_resp.json()["statistics"]["total_files"] >= 2

    diff_resp = client.get(f"/api/v1/analyses/{analysis_id}/diff")
    assert diff_resp.status_code == 200
    assert isinstance(diff_resp.json(), list)

    status_resp = client.get(f"/api/v1/analyses/{analysis_id}/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["analysis_id"] == analysis_id

    # 4. Build & inspect dependency graph
    build_graph_resp = client.post(f"/api/v1/analyses/{analysis_id}/build-graph")
    assert build_graph_resp.status_code == 201
    assert build_graph_resp.json()["total_nodes"] > 0

    graph_stats_resp = client.get(f"/api/v1/analyses/{analysis_id}/graph/statistics")
    assert graph_stats_resp.status_code == 200
    assert graph_stats_resp.json()["total_nodes"] > 0

    # 5. Run impact, evidence quality, and risk analysis
    impact_resp = client.post(f"/api/v1/analyses/{analysis_id}/analyze-impact")
    assert impact_resp.status_code == 201

    evidence_resp = client.get(f"/api/v1/analyses/{analysis_id}/evidence-quality")
    assert evidence_resp.status_code in (200, 400)

    risk_resp = client.post(f"/api/v1/analyses/{analysis_id}/analyze-risk")
    assert risk_resp.status_code in (200, 400)
    if risk_resp.status_code == 200:
        assert "statistics" in risk_resp.json()

    # 6. Discover & prioritize tests
    discover_resp = client.post(f"/api/v1/analyses/{analysis_id}/discover-tests")
    assert discover_resp.status_code == 201
    assert "total_discovered_tests" in discover_resp.json()["summary"]

    summary_resp = client.get(f"/api/v1/analyses/{analysis_id}/test-discovery-summary")
    assert summary_resp.status_code == 200
    assert "total_discovered_tests" in summary_resp.json()

    plan_resp = client.post(
        f"/api/v1/analyses/{analysis_id}/prioritize-tests",
        json={"selection_mode": "IMPACT_BASED", "constraints": {"max_tests": 10}},
    )
    assert plan_resp.status_code == 201
    assert "plan_id" in plan_resp.json()

    # 7. Repository execution analytics
    analytics_resp = client.get(f"/api/v1/repositories/{target_repo_id}/execution-analytics")
    assert analytics_resp.status_code == 200
    assert "summary" in analytics_resp.json()
