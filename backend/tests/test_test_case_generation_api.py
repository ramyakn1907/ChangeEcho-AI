"""API integration tests for Test Case Generation Agent execution, retrieval, persistence, and preservation."""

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
from app.db.models import TestExecution, TestSuggestion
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

    db_file = tmp_path / "test_tcg_api.db"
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


def test_test_case_generation_api_persistence_filters_and_preservation(
    client_and_session: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, TestingSession = client_and_session

    assert any(a["agent_name"] == "test_case_generation" for a in client.get("/api/v1/agents").json())
    assert client.get("/api/v1/analyses/999999/generated-test-cases").status_code == 404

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
        data={"name": "tcg-v1"},
        files={"file": ("v1.zip", v1, "application/zip")},
    ).json()
    r2 = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "tcg-v2"},
        files={"file": ("v2.zip", v2, "application/zip")},
    ).json()

    aid = client.post(
        f"/api/v1/repositories/{r2['repository_id']}/analyze-changes",
        json={"baseline_repository_id": r1["repository_id"]},
    ).json()["analysis_id"]
    assert client.post(f"/api/v1/analyses/{aid}/build-graph").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-impact").status_code == 201
    assert client.post(f"/api/v1/analyses/{aid}/analyze-risk").status_code == 200

    # Seed an existing manual TestSuggestion and TestExecution to verify preservation
    with TestingSession() as db:
        db.add(
            TestSuggestion(
                analysis_id=aid,
                test_name="manual_existing_test",
                test_type="unit",
                description="Manual test",
                priority="high",
                status="suggested",
                source_agent="manual",
            )
        )
        db.add(TestExecution(analysis_id=aid, execution_status="completed"))
        db.commit()

    assert client.get(f"/api/v1/analyses/{aid}/generated-test-cases").status_code == 404

    # Execute test_strategy then test_case_generation
    assert (
        client.post(
            f"/api/v1/analyses/{aid}/agents/execute",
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
        ).status_code
        == 200
    )

    # Repeated execution must not duplicate generated TestSuggestion rows
    assert (
        client.post(
            f"/api/v1/analyses/{aid}/agents/execute",
            json={
                "requests": [
                    {
                        "agent_name": "test_case_generation",
                        "task_input": {"task_type": "test_case_generation"},
                    }
                ]
            },
        ).status_code
        == 200
    )

    get_resp = client.get(f"/api/v1/analyses/{aid}/generated-test-cases?limit=2&offset=0")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["total_test_cases"] >= 2
    assert len(data["test_cases"]) <= 2

    with TestingSession() as db:
        manual_count = (
            db.query(TestSuggestion)
            .filter_by(analysis_id=aid, source_agent="manual")
            .count()
        )
        gen_count = (
            db.query(TestSuggestion)
            .filter_by(analysis_id=aid, source_agent="test_case_generation")
            .count()
        )
        exec_count = db.query(TestExecution).filter_by(analysis_id=aid).count()
        assert manual_count == 1
        assert gen_count == data["total_test_cases"]
        assert exec_count == 1

    # Filter by category
    pos_resp = client.get(
        f"/api/v1/analyses/{aid}/generated-test-cases?test_category=POSITIVE"
    )
    assert pos_resp.status_code == 200
    assert all(tc["test_category"] == "POSITIVE" for tc in pos_resp.json()["test_cases"])
