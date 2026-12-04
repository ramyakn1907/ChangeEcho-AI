"""Unit & API tests for Docker sandbox health readiness and /run endpoint."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Analysis, GeneratedTestCodeRecord, Repository
from app.db.session import Base, get_db
from app.main import app
from app.sandbox.config import SandboxConfig
from app.sandbox.docker_runner import (
    DockerImageMissingError,
    DockerSandboxRunner,
    DockerUnavailableError,
)
from app.sandbox.health import check_sandbox_readiness


class _HealthRunner(DockerSandboxRunner):
    def __init__(self, *, docker_ok: bool = True, image_ok: bool = True) -> None:
        super().__init__()
        self._docker_ok = docker_ok
        self._image_ok = image_ok

    def check_connectivity(self, config: SandboxConfig):
        if not self._docker_ok:
            raise DockerUnavailableError("Docker daemon unreachable")
        return object()

    def verify_local_image(self, client, image_name: str) -> None:
        if not self._image_ok:
            raise DockerImageMissingError(f"Missing image {image_name}")


def test_sandbox_health_readiness_states() -> None:
    cfg_enabled = SandboxConfig(enabled=True, image_name="changeecho-sandbox:latest")
    cfg_disabled = SandboxConfig(enabled=False, image_name="changeecho-sandbox:latest")

    down = check_sandbox_readiness(runner=_HealthRunner(docker_ok=False), config=cfg_enabled)
    assert down.ready is False
    assert down.docker_available is False

    no_img = check_sandbox_readiness(runner=_HealthRunner(docker_ok=True, image_ok=False), config=cfg_enabled)
    assert no_img.ready is False
    assert no_img.docker_available is True
    assert no_img.image_available is False

    disabled = check_sandbox_readiness(runner=_HealthRunner(docker_ok=True, image_ok=True), config=cfg_disabled)
    assert disabled.ready is False
    assert disabled.sandbox_enabled is False
    assert disabled.docker_available is True
    assert disabled.image_available is True

    ready = check_sandbox_readiness(runner=_HealthRunner(docker_ok=True, image_ok=True), config=cfg_enabled)
    assert ready.ready is True
    assert ready.sandbox_enabled is True
    assert ready.config_valid is True


def test_sandbox_health_and_run_disabled_api_endpoints(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SANDBOX_ENABLED", "false")
    get_settings.cache_clear()

    db_file = tmp_path / "sbx_health.db"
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
        with TestingSession() as db:
            repo = Repository(name="r", source_type="zip")
            db.add(repo)
            db.flush()
            a = Analysis(repository_id=repo.id, status="completed")
            db.add(a)
            db.flush()
            db.add(
                GeneratedTestCodeRecord(
                    analysis_id=a.id,
                    code_identifier="c1",
                    test_case_id="tc1",
                    language="python",
                    framework="pytest",
                    file_name="test_c1.py",
                    source_code="def test_c1():\n    assert True\n",
                    generation_status="generated",
                    generation_mode="deterministic_fallback",
                    human_review_required=False,
                )
            )
            db.commit()
            aid = a.id

        with TestClient(app) as client:
            h = client.get("/api/v1/health/sandbox")
            assert h.status_code == 200
            assert h.json()["sandbox_enabled"] is False
            assert h.json()["ready"] is False

            created = client.post(
                f"/api/v1/analyses/{aid}/test-executions",
                json={"generated_code_ids": ["c1"], "explicit_approval": True, "approved_by": "qa"},
            )
            assert created.status_code == 201
            eid = created.json()["execution_id"]

            run_resp = client.post(f"/api/v1/test-executions/{eid}/run")
            assert run_resp.status_code == 503
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
