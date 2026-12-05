"""Prompt 36 end-to-end integration tests: repository -> ingestion -> analysis -> downstream.

Everything runs offline: the "GitHub" repository is a real local Git repository, and every
clone the API performs is a real `git clone --depth 1 --single-branch` of it (matching
production ingestion), so shallow-history handling is exercised for real. Only the network
location is substituted; no analysis results are mocked.
"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.db.models import Analysis, ChangedFile, EvidenceRecord, ImpactFinding, TestExecution
from app.db.session import Base, get_db
from app.main import create_app
from app.services import diff_service

GITHUB_URL = "https://github.com/octocat/e2e-sample"

V1 = {
    "app/__init__.py": "",
    "app/calc.py": "def add(a, b):\n    return a + b\n",
    "app/service.py": "from app.calc import add\n\n\ndef total(x):\n    return add(x, 1)\n",
    "tests/test_calc.py": "from app.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
}
V2_CALC = "def add(a, b, c=0):\n    return a + b + c\n"
V3_SERVICE = "from app.calc import add\n\n\ndef total(x):\n    return add(x, 2)\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def origin_repo(tmp_path: Path) -> tuple[Path, list[str]]:
    """Local stand-in for the GitHub repository: three commits on main."""
    repo = tmp_path / "origin"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "e2e@example.com")
    _git(repo, "config", "user.name", "E2E")
    for rel, content in V1.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(content, encoding="utf-8")
    shas = [_commit_all(repo, "v1")]
    (repo / "app/calc.py").write_text(V2_CALC, encoding="utf-8")
    shas.append(_commit_all(repo, "v2: add optional arg"))
    (repo / "app/service.py").write_text(V3_SERVICE, encoding="utf-8")
    shas.append(_commit_all(repo, "v3: change increment"))
    return repo, shas


@pytest.fixture()
def e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    origin_repo: tuple[Path, list[str]],
) -> Generator[dict[str, Any], None, None]:
    origin, shas = origin_repo
    ws_root = tmp_path / "workspaces"
    ws_root.mkdir()
    monkeypatch.setenv("INGESTION_WORKSPACE_DIR", str(ws_root))
    monkeypatch.setenv("SANDBOX_ENABLED", "false")
    # Production-like: with DEBUG=true FastAPI returns raw tracebacks on 500 responses.
    monkeypatch.setenv("DEBUG", "false")
    get_settings.cache_clear()

    clones: list[Path] = []

    def shallow_clone(repository_url: str, branch: str | None = None, **_kw: Any) -> Path:
        assert repository_url.startswith(GITHUB_URL)
        dest = Path(tempfile.mkdtemp(prefix="repo_", dir=ws_root)) / "e2e-sample"
        args = ["clone", "--depth", "1", "--single-branch"]
        if branch:
            args += ["--branch", branch]
        _git(ws_root, *args, origin.as_uri(), str(dest))
        clones.append(dest)
        return dest

    for module in (
        "app.api.v1.ingestion",
        "app.api.v1.analyses",
        "app.api.v1.graph",
        "app.services.orchestration_service",
    ):
        monkeypatch.setattr(f"{module}.clone_repository", shallow_clone)
    # The local origin is a file:// URL; production requires a validated GitHub origin.
    monkeypatch.setattr(diff_service, "validate_github_url", lambda _url: None)

    engine = create_engine(
        f"sqlite:///{tmp_path / 'e2e.db'}", connect_args={"check_same_thread": False}
    )
    sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False) as client:
        yield {
            "client": client,
            "sessions": sessions,
            "shas": shas,
            "ws_root": ws_root,
            "clones": clones,
        }
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _analysis_count(sessions: sessionmaker) -> int:
    with sessions() as db:
        return int(db.execute(select(func.count(Analysis.id))).scalar_one())


def _create_and_ingest(client: TestClient) -> int:
    created = client.post(
        "/api/v1/repositories/",
        json={"name": "e2e-sample", "source_type": "github", "repository_url": GITHUB_URL},
    )
    assert created.status_code == 201, created.text
    repo_id = int(created.json()["id"])
    ingested = client.post(f"/api/v1/repositories/{repo_id}/ingest")
    assert ingested.status_code == 200, ingested.text
    return repo_id


# --------------------------------------------------------------------------- happy path


def test_repository_ingestion_workflow(e2e: dict[str, Any]) -> None:
    client: TestClient = e2e["client"]
    repo_id = _create_and_ingest(client)

    repo = client.get(f"/api/v1/repositories/{repo_id}")
    assert repo.status_code == 200
    assert repo.json()["ingestion_status"] == "completed"

    meta = client.get(f"/api/v1/repositories/{repo_id}/metadata")
    assert meta.status_code == 200
    assert meta.json()["commit_sha"] == e2e["shas"][-1]

    files = client.get(f"/api/v1/repositories/{repo_id}/files")
    assert files.status_code == 200
    paths = {f["relative_path"] for f in files.json()["files"]}
    assert {"app/calc.py", "app/service.py", "tests/test_calc.py"} <= paths

    # Temporary clone workspaces are cleaned up after ingestion.
    assert all(not c.exists() for c in e2e["clones"])


def test_analysis_lifecycle_and_downstream_pipeline(e2e: dict[str, Any]) -> None:
    client: TestClient = e2e["client"]
    sessions: sessionmaker = e2e["sessions"]
    v1, v2, _v3 = e2e["shas"]
    repo_id = _create_and_ingest(client)

    listed = client.get(f"/api/v1/analyses?repository_id={repo_id}")
    assert listed.status_code == 200
    assert listed.json()["total"] == 0

    # Explicit base/target hashes, neither of which is the shallow clone's only commit.
    resp = client.post(
        f"/api/v1/repositories/{repo_id}/analyze-changes",
        json={"base_commit": v1, "target_commit": v2},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    analysis_id = body["analysis_id"]
    assert body["status"] == "completed"
    assert (body["base_commit"], body["target_commit"]) == (v1, v2)
    assert [f["file_path"] for f in body["files"]] == ["app/calc.py"]

    # The returned ID is the real persisted record.
    with sessions() as db:
        rows = db.execute(select(Analysis)).scalars().all()
        assert [a.id for a in rows] == [analysis_id]
        assert db.execute(
            select(func.count(ChangedFile.id)).where(ChangedFile.analysis_id == analysis_id)
        ).scalar_one() == 1

    status_resp = client.get(f"/api/v1/analyses/{analysis_id}/status")
    assert status_resp.status_code == 200
    st = status_resp.json()
    assert st["status"] == "completed"
    assert st["completed_stages"] == ["validate_readiness", "diff_analysis"]
    assert "dependency_graph" in st["pending_stages"]
    assert 0 < st["progress_percentage"] < 100

    listed = client.get(f"/api/v1/analyses?repository_id={repo_id}").json()
    assert listed["total"] == 1
    assert listed["items"][0]["analysis_id"] == analysis_id
    assert listed["items"][0]["changed_file_count"] == 1
    assert listed["items"][0]["repository_name"] == "e2e-sample"

    assert client.get(f"/api/v1/analyses/{analysis_id}/changes").status_code == 200
    diff = client.get(f"/api/v1/analyses/{analysis_id}/diff")
    assert diff.status_code == 200
    assert "c=0" in diff.json()[0]["unified_diff"]

    # Downstream stages, invoked exactly as the frontend does, using the returned ID.
    for path in ("build-graph", "analyze-impact", "assess-evidence", "analyze-risk"):
        r = client.post(f"/api/v1/analyses/{analysis_id}/{path}", json={})
        assert r.status_code in (200, 201), f"{path}: {r.status_code} {r.text[:300]}"

    for path in ("graph", "graph/cycles", "impact", "risk", "evidence-quality"):
        r = client.get(f"/api/v1/analyses/{analysis_id}/{path}")
        assert r.status_code == 200, f"{path}: {r.status_code} {r.text[:300]}"

    # Dependency-impact is produced by the dependency-impact agent, not analyze-impact. For an
    # existing analysis whose agent has not run, the 404 says so (not "analysis not found").
    dep = client.get(f"/api/v1/analyses/{analysis_id}/dependency-impact")
    assert dep.status_code == 404
    assert "No successful dependency_impact result" in dep.json()["detail"]

    impact = client.get(f"/api/v1/analyses/{analysis_id}/impact").json()
    assert impact["analysis_id"] == analysis_id


def test_default_comparison_on_shallow_clone_uses_head_parent(e2e: dict[str, Any]) -> None:
    client: TestClient = e2e["client"]
    _v1, v2, v3 = e2e["shas"]
    repo_id = _create_and_ingest(client)

    resp = client.post(f"/api/v1/repositories/{repo_id}/analyze-changes", json={})
    assert resp.status_code == 201, resp.text
    assert (resp.json()["base_commit"], resp.json()["target_commit"]) == (v2, v3)
    assert [f["file_path"] for f in resp.json()["files"]] == ["app/service.py"]


def test_assess_evidence_workflow_is_persisted_scoped_and_idempotent(e2e: dict[str, Any]) -> None:
    """Regression for 'Assess Evidence does nothing': the endpoint must assess exactly the
    analysis's impact findings, persist the result (GET flips from 400 'not run' to 200),
    and be safe to repeat without creating duplicate rows."""
    client: TestClient = e2e["client"]
    sessions: sessionmaker = e2e["sessions"]
    repo_id = _create_and_ingest(client)

    # A second analysis on the same repository, to prove the assessment is scoped by ID.
    first = client.post(f"/api/v1/repositories/{repo_id}/analyze-changes", json={}).json()["analysis_id"]
    v1, v2, _ = e2e["shas"]
    analysis_id = client.post(
        f"/api/v1/repositories/{repo_id}/analyze-changes",
        json={"base_commit": v1, "target_commit": v2},
    ).json()["analysis_id"]
    assert analysis_id != first

    # Without impact findings the assessment is refused with an actionable reason.
    no_findings = client.post(f"/api/v1/analyses/{analysis_id}/assess-evidence", json={})
    assert no_findings.status_code == 400

    assert client.post(f"/api/v1/analyses/{analysis_id}/build-graph", json={}).status_code == 201
    impact = client.post(f"/api/v1/analyses/{analysis_id}/analyze-impact", json={})
    assert impact.status_code == 201
    total_findings = impact.json()["total_findings"]
    assert total_findings > 0

    before = client.get(f"/api/v1/analyses/{analysis_id}/evidence-quality")
    assert before.status_code == 400
    assert "has not been run" in before.json()["detail"]

    def row_counts() -> tuple[int, int]:
        with sessions() as db:
            return (
                int(db.execute(select(func.count(ImpactFinding.id))).scalar_one()),
                int(db.execute(select(func.count(EvidenceRecord.id))).scalar_one()),
            )

    counts_before = row_counts()
    first_run = client.post(f"/api/v1/analyses/{analysis_id}/assess-evidence", json={})
    assert first_run.status_code == 200, first_run.text
    report = first_run.json()
    assert report["analysis_id"] == analysis_id
    assert report["total_findings"] == total_findings
    assert sum(report["evidence_quality_distribution"].values()) == total_findings
    assert all(a["assessed_at"] for a in report["assessments"])

    after = client.get(f"/api/v1/analyses/{analysis_id}/evidence-quality")
    assert after.status_code == 200
    assert after.json()["total_findings"] == total_findings
    assert after.json()["total_issues"] == report["total_issues"]

    with sessions() as db:
        strengths = db.execute(
            select(ImpactFinding.evidence_strength).where(ImpactFinding.analysis_id == analysis_id)
        ).scalars().all()
    assert len(strengths) == total_findings and all(strengths)

    # Repeating the assessment updates in place: no duplicate findings or evidence rows.
    second_run = client.post(f"/api/v1/analyses/{analysis_id}/assess-evidence", json={})
    assert second_run.status_code == 200
    assert second_run.json()["total_findings"] == total_findings
    assert second_run.json()["evidence_quality_distribution"] == report["evidence_quality_distribution"]
    assert row_counts() == counts_before

    # The other analysis was not touched.
    untouched = client.get(f"/api/v1/analyses/{first}/evidence-quality")
    assert untouched.status_code == 400

    assert client.post("/api/v1/analyses/9999/assess-evidence", json={}).status_code == 404


# --------------------------------------------------------------------------- failures


def test_invalid_repository_id(e2e: dict[str, Any]) -> None:
    client: TestClient = e2e["client"]
    assert client.get("/api/v1/repositories/9999").status_code == 404
    assert client.post("/api/v1/repositories/9999/ingest").status_code == 404
    assert client.post("/api/v1/repositories/9999/analyze-changes", json={}).status_code == 404
    assert client.get("/api/v1/analyses?repository_id=9999").status_code == 404
    assert _analysis_count(e2e["sessions"]) == 0


def test_invalid_analysis_id_returns_404_on_every_reported_endpoint(e2e: dict[str, Any]) -> None:
    """The endpoints from the bug report exist; they 404 only because the ID does not."""
    client: TestClient = e2e["client"]
    registered = {getattr(r, "path", "") for r in client.app.routes}  # type: ignore[attr-defined]
    for path in ("impact", "risk", "evidence-quality", "dependency-impact", "graph", "graph/cycles", "status"):
        assert f"/api/v1/analyses/{{analysis_id}}/{path}" in registered
        resp = client.get(f"/api/v1/analyses/9999/{path}")
        assert resp.status_code == 404, path
        assert "not found" in resp.json()["detail"].lower()


def test_missing_base_and_target_commits_create_no_record(e2e: dict[str, Any]) -> None:
    client: TestClient = e2e["client"]
    repo_id = _create_and_ingest(client)

    missing_base = client.post(
        f"/api/v1/repositories/{repo_id}/analyze-changes",
        json={"base_commit": "1" * 40},
    )
    assert missing_base.status_code == 422
    assert "base commit" in missing_base.json()["detail"]

    missing_target = client.post(
        f"/api/v1/repositories/{repo_id}/analyze-changes",
        json={"target_commit": "2" * 40},
    )
    assert missing_target.status_code == 422
    assert "target commit" in missing_target.json()["detail"]
    assert "does not exist" in missing_target.json()["detail"]

    assert _analysis_count(e2e["sessions"]) == 0
    assert client.get(f"/api/v1/analyses?repository_id={repo_id}").json()["total"] == 0


def test_analysis_persistence_failure_leaves_no_partial_record(
    e2e: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client: TestClient = e2e["client"]
    repo_id = _create_and_ingest(client)

    def broken_persist(*_a: Any, **_k: Any) -> None:
        raise SQLAlchemyError("simulated database write failure")

    monkeypatch.setattr("app.api.v1.analyses._persist_analysis_results", broken_persist)
    resp = client.post(f"/api/v1/repositories/{repo_id}/analyze-changes", json={})
    assert resp.status_code == 500
    assert "simulated" not in resp.text  # internal error details are not leaked
    assert _analysis_count(e2e["sessions"]) == 0


def test_unavailable_sandbox_blocks_execution_without_host_fallback(e2e: dict[str, Any]) -> None:
    client: TestClient = e2e["client"]
    health = client.get("/api/v1/health/sandbox")
    assert health.status_code == 200
    assert health.json()["ready"] is False

    run = client.post("/api/v1/test-executions/1/run", json={})
    assert run.status_code == 503
    assert "disabled" in run.json()["detail"].lower()


# --------------------------------------------------------------------------- database


def test_sqlite_schema_update_adds_missing_test_execution_columns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: long-lived DBs lacked test_executions.current_stage & co., so every ORM
    query joining test_executions to analyses failed with 'no such column'."""
    from app.db import session as db_session

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        for col in ("current_stage", "progress_percentage", "retry_count", "pipeline_state_json", "diff_metadata"):
            conn.execute(text(f"ALTER TABLE test_executions DROP COLUMN {col}"))
        conn.execute(text(
            "INSERT INTO repositories (id, name, source_type, default_branch, ingestion_status, created_at, updated_at) "
            "VALUES (1, 'legacy', 'GITHUB', 'main', 'COMPLETED', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        conn.execute(text(
            "INSERT INTO analyses (id, repository_id, status, progress_percentage, retry_count, created_at, updated_at) "
            "VALUES (7, 1, 'COMPLETED', 0, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))

    query = select(TestExecution).join(Analysis, TestExecution.analysis_id == Analysis.id)
    with Session(engine) as db, pytest.raises(OperationalError, match="no such column: test_executions.current_stage"):
        db.execute(query).all()

    monkeypatch.setattr(db_session, "engine", engine)
    monkeypatch.setattr(db_session, "settings", Settings(DATABASE_URL=str(engine.url)))
    db_session._ensure_sqlite_schema_updates()

    with Session(engine) as db:
        assert db.execute(query).all() == []
        assert db.execute(select(Analysis.id)).scalars().all() == [7]  # existing data preserved
    engine.dispose()


def test_relative_sqlite_url_is_anchored_to_backend_dir() -> None:
    resolved = Settings(DATABASE_URL="sqlite:///./changeecho.db").DATABASE_URL
    assert resolved == f"sqlite:///{(BACKEND_DIR / 'changeecho.db').resolve().as_posix()}"
    assert Settings(DATABASE_URL="sqlite:///:memory:").DATABASE_URL == "sqlite:///:memory:"
    assert Settings(DATABASE_URL="postgresql://u@h/db").DATABASE_URL == "postgresql://u@h/db"
