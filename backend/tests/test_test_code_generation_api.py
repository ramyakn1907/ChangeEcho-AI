"""API integration tests for Test Code Generation Agent execution, retrieval, persistence, and preservation."""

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
from app.db.models import GeneratedTestCodeRecord, TestExecution, TestSuggestion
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

    db_file = tmp_path / "test_tcg_code_api.db"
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


def _create_analysis_with_code(client: TestClient) -> int:
    v1 = _zip_bytes(
        {
            "app/billing.py": (
                "def calculate_total(amount: float) -> float:\n"
                "    return round(amount, 2)\n"
            ),
            "app/api.py": (
                "from billing import calculate_total\n\n"
                "def invoice_endpoint(amount: float) -> float:\n"
                "    return calculate_total(amount)\n"
            ),
        }
    )
    v2 = _zip_bytes(
        {
            "app/billing.py": (
                "def calculate_total(amount: float, tax: float = 0.1) -> float:\n"
                "    return round(amount * (1.0 + tax), 2)\n"
            ),
            "app/api.py": (
                "from billing import calculate_total\n\n"
                "def invoice_endpoint(amount: float) -> float:\n"
                "    return calculate_total(amount, 0.1)\n"
            ),
        }
    )
    r1 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "billing-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    )
    assert r1.status_code == 201, r1.text
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "billing-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    )
    assert r2.status_code == 201, r2.text

    ana = client.post(
        f"/api/v1/repositories/{r2.json()['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1.json()["repository_id"]},
    )
    assert ana.status_code in (200, 201), ana.text
    aid = int(ana.json()["analysis_id"])
    assert client.post(f"/api/v1/analyses/{aid}/build-graph").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-impact").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-risk").status_code == 200
    return aid


def test_test_code_generation_end_to_end_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session
    analysis_id = _create_analysis_with_code(client)

    with TestingSession() as db:
        manual_suggestion = TestSuggestion(
            analysis_id=analysis_id,
            test_name="manual_billing_smoke",
            test_type="UNIT",
            description="User-authored suggestion",
            priority="HIGH",
            status="approved",
            source_agent="manual",
        )
        existing_exec = TestExecution(
            analysis_id=analysis_id,
            execution_status="completed",
        )
        db.add(manual_suggestion)
        db.add(existing_exec)
        db.commit()
        manual_id = manual_suggestion.id
        exec_id = existing_exec.id

    run_resp = client.post(
        f"/api/v1/analyses/{analysis_id}/agents/execute",
        json={
            "requests": [
                {"agent_name": "test_strategy", "task_input": {"task_type": "test_strategy"}},
                {
                    "agent_name": "test_case_generation",
                    "task_input": {"task_type": "test_case_generation"},
                    "depends_on": ["test_strategy"],
                },
            ]
        },
    )
    assert run_resp.status_code == 200, run_resp.text
    assert all(r["status"] == "success" for r in run_resp.json()["results"])

    run_code = client.post(
        f"/api/v1/analyses/{analysis_id}/agents/execute",
        json={
            "requests": [
                {"agent_name": "test_code_generation", "task_input": {"task_type": "test_code_generation"}},
            ]
        },
    )
    assert run_code.status_code == 200, run_code.text
    assert all(r["status"] == "success" for r in run_code.json()["results"])

    ret = client.get(f"/api/v1/analyses/{analysis_id}/generated-test-code")
    assert ret.status_code == 200, ret.text
    ret_json = ret.json()
    assert ret_json["analysis_id"] == analysis_id
    assert ret_json["agent_name"] == "test_code_generation"
    assert ret_json["total_artifacts"] >= 1
    first_artifact = ret_json["artifacts"][0]
    code_id = first_artifact["generated_code_id"]
    assert first_artifact["language"] == "python"
    assert first_artifact["framework"] == "pytest"
    assert first_artifact["validation"]["syntax_valid"] is True

    by_id = client.get(f"/api/v1/analyses/{analysis_id}/generated-test-code/{code_id}")
    assert by_id.status_code == 200, by_id.text
    assert by_id.json()["generated_code_id"] == code_id

    # Filtering & pagination
    filtered = client.get(
        f"/api/v1/analyses/{analysis_id}/generated-test-code",
        params={"language": "python", "framework": "pytest", "limit": 1, "offset": 0},
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["artifacts"]) == 1

    # Re-run idempotency and preservation check
    rerun = client.post(
        f"/api/v1/analyses/{analysis_id}/agents/execute",
        json={"requests": [{"agent_name": "test_code_generation", "task_input": {"task_type": "test_code_generation"}}]},
    )
    assert rerun.status_code == 200

    with TestingSession() as db:
        rows = list(
            db.execute(
                select(GeneratedTestCodeRecord).where(
                    GeneratedTestCodeRecord.analysis_id == analysis_id
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == ret_json["total_artifacts"]
        assert db.get(TestSuggestion, manual_id) is not None
        assert db.get(TestExecution, exec_id) is not None


def test_generated_test_code_404_cases(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = client_and_session

    assert client.get("/api/v1/analyses/999999/generated-test-code").status_code == 404
    assert client.get("/api/v1/analyses/999999/generated-test-code/missing").status_code == 404

    analysis_id = _create_analysis_with_code(client)
    assert client.get(f"/api/v1/analyses/{analysis_id}/generated-test-code").status_code == 404
    assert client.get(f"/api/v1/analyses/{analysis_id}/generated-test-code/missing").status_code == 404
