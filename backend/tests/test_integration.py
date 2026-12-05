"""Prompt 36: End-to-end API integration tests with isolated test database."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import Base, get_db
from app.main import create_app


@pytest.fixture()
def integration_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Create a TestClient backed by an isolated temporary SQLite database."""
    db_path = tmp_path / "test_integration.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def test_health_and_sandbox_readiness(integration_client: TestClient) -> None:
    """Health and sandbox readiness endpoints return 200 OK."""
    health = integration_client.get("/api/v1/health")
    assert health.status_code == 200

    sandbox = integration_client.get("/api/v1/health/sandbox")
    assert sandbox.status_code == 200
    assert "sandbox_enabled" in sandbox.json()


def test_repository_crud_and_missing_analysis_404s(integration_client: TestClient) -> None:
    """Repository CRUD works and non-existent analysis returns honest 404."""
    create_resp = integration_client.post(
        "/api/v1/repositories/",
        json={
            "name": "integration-repo",
            "source_type": "github",
            "repository_url": "https://github.com/example/integration-repo",
            "default_branch": "main",
        },
    )
    assert create_resp.status_code in (200, 201)
    repo = create_resp.json()
    repo_id = repo["id"]

    list_resp = integration_client.get("/api/v1/repositories/?skip=0&limit=100")
    assert list_resp.status_code == 200
    assert any(r["id"] == repo_id for r in list_resp.json()["items"])

    detail_resp = integration_client.get(f"/api/v1/repositories/{repo_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["name"] == "integration-repo"

    # Non-existent analysis ID must return 404, not 200
    for path in [
        "/api/v1/analyses/999/graph",
        "/api/v1/analyses/999/impact",
        "/api/v1/analyses/999/risk",
        "/api/v1/analyses/999/evidence-quality",
        "/api/v1/analyses/999/test-strategy",
        "/api/v1/analyses/999/discovered-tests",
        "/api/v1/analyses/999/test-executions",
        "/api/v1/analyses/999/orchestrations",
    ]:
        resp = integration_client.get(path)
        assert resp.status_code == 404, f"Expected 404 for {path}, got {resp.status_code}"
